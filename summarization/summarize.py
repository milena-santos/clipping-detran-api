import time
from uuid import uuid4

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from llm import complete
from llm.errors import CompletionError
from llm.groq import Groq, retry_after
from summarization.extract import extract_pending, store
from summarization.models import ArticleSummary, ArticleText
from summarization.progress import SUMMARY_LABELS, report_article
from summarization.read import read_page
from summarization.reply import summary_text
from summarization.summary_prompt import RESPONSE_FORMAT, messages

PROVIDER = "groq"
MAX_ATTEMPTS = ArticleSummary.MAX_ATTEMPTS
PROCESSING_PERIOD = ArticleSummary.RESERVATION_PERIOD
RATE_LIMIT_WAITS = 6
MANUAL_READ_TIMEOUT = 8
SOURCE_READ_ERROR = "Could not read the source page. Try again later."


def summarize_one(article_id, now):
    from articles.models import Article

    article = Article.objects.filter(id=article_id).first()
    if article is None:
        return None
    return summarize_article(text_ready(article, now), manual=True)


def text_ready(article, now):
    text = ArticleText.objects.filter(article=article).first()
    if text is None:
        return read_one(article, now)
    if text.status == ArticleText.Status.PENDING:
        return read_one(article, now)
    return text


def read_one(article, now):
    reading = read_page(article.url, article.title, timeout=MANUAL_READ_TIMEOUT)
    if reading.status == ArticleText.Status.PENDING:
        reading = read_page(article.url, article.title, timeout=MANUAL_READ_TIMEOUT)
    return store(article, reading, now)


def summarize_pending(now, on_event=None, article_ids=None):
    extract_pending(now, on_event, article_ids)
    deadline = timezone.now() - PROCESSING_PERIOD
    articles = articles_to_summarize(deadline)
    if article_ids is not None:
        articles = articles.filter(article_id__in=article_ids)
    articles = list(articles)
    total = len(articles)
    stored = []
    for index, text in enumerate(articles, start=1):
        article = text.article
        report_article(
            on_event,
            article,
            "summary_check",
            "Checking whether the article has enough text.",
            index=index,
            total=total,
        )
        summary = summarize_article(text, on_event=on_event)
        if summary is None:
            continue
        report_article(
            on_event,
            article,
            "summary_result",
            SUMMARY_LABELS[summary.status],
            status=summary.status,
            index=index,
            total=total,
        )
        stored.append(summary)
    return stored


def articles_to_summarize(deadline):
    return (
        ArticleText.objects.filter(article__in=pending_articles(deadline))
        .select_related("article")
        .order_by("article_id")
    )


def pending_articles(deadline):
    from articles.models import Article

    return Article.objects.filter(
        Q(summary__isnull=True)
        | Q(summary__status=ArticleSummary.Status.PENDING)
        | Q(summary__status=ArticleSummary.Status.PROCESSING, summary__started_at__lte=deadline)
        | Q(summary__status=ArticleSummary.Status.PROCESSING, summary__started_at__isnull=True)
    )


def summarize_article(text, manual=False, on_event=None):
    if text is None:
        return None
    summary, body = reserve_summary(text, manual)
    if body is None:
        return summary
    return call_model(summary, summary.reservation_id, body, text.article, on_event)


def reserve_summary(text, manual):
    from articles.models import Article

    status = ArticleSummary.Status
    with transaction.atomic():
        article = Article.objects.select_for_update(no_key=True).filter(pk=text.article_id).first()
        if article is None:
            return None, None
        current_text = ArticleText.objects.filter(article=article).first()
        if current_text is None:
            return None, None
        text = current_text
        summary, _ = ArticleSummary.objects.select_for_update().get_or_create(
            article_id=text.article_id,
            defaults={"status": status.PENDING},
        )
        now = timezone.now()
        if summary.status == status.PROCESSING:
            if summary.started_at is not None and summary.started_at > now - PROCESSING_PERIOD:
                return summary, None
        elif summary.status != status.PENDING and not manual:
            return summary, None

        if text.status == ArticleText.Status.PENDING:
            summary.last_error = SOURCE_READ_ERROR
            summary.save(update_fields=["last_error"])
            return summary, None
        if (
            text.status == ArticleText.Status.UNAVAILABLE
            or len(text.body) < ArticleText.MINIMUM_SUMMARY_BODY
        ):
            summary.status = status.UNAVAILABLE
            if summary.summary:
                summary.status = status.COMPLETED
            summary.last_error = text.error or "Page has no article text."
            summary.reservation_id = None
            summary.save(update_fields=["status", "last_error", "reservation_id"])
            return summary, None

        if manual and summary.status in (status.COMPLETED, status.FAILED, status.UNAVAILABLE):
            summary.attempt_count = 0
        if summary.attempt_count >= MAX_ATTEMPTS:
            summary.status = failure_status(summary)
            summary.last_error = "Summary attempt expired."
            summary.reservation_id = None
            summary.save(update_fields=["status", "last_error", "reservation_id"])
            return summary, None

        reservation_id = uuid4()
        summary.reservation_id = reservation_id
        summary.status = status.PROCESSING
        summary.started_at = now
        summary.attempt_count += 1
        summary.last_error = ""
        summary.save(
            update_fields=["reservation_id", "status", "started_at", "attempt_count", "last_error"]
        )
        return summary, text.body


def call_model(summary, reservation_id, body, article, on_event):
    expires_at = summary.started_at + PROCESSING_PERIOD
    try:
        text = complete_summary(body, expires_at, article, on_event)
        if text == "":
            raise CompletionError("The model did not return a summary.")
    except CompletionError as exc:
        updates = {"status": failure_status(summary), "last_error": str(exc)}
        if not summary.summary:
            updates["model_name"] = Groq.model
    else:
        status = ArticleSummary.Status.COMPLETED
        if text is None:
            status = ArticleSummary.Status.UNAVAILABLE
            text = ""
        updates = {
            "status": status,
            "summary": text,
            "model_name": Groq.model,
            "model_version": "",
            "last_error": "",
        }
    ArticleSummary.objects.filter(
        pk=summary.pk,
        reservation_id=reservation_id,
        status=ArticleSummary.Status.PROCESSING,
        started_at__gt=timezone.now() - PROCESSING_PERIOD,
    ).update(reservation_id=None, **updates)
    return ArticleSummary.objects.filter(pk=summary.pk).first()


def failure_status(summary):
    if summary.summary:
        return ArticleSummary.Status.COMPLETED
    if summary.attempt_count >= MAX_ATTEMPTS:
        return ArticleSummary.Status.FAILED
    return ArticleSummary.Status.PENDING


def complete_summary(body, expires_at, article, on_event):
    waits = 0
    while waits < RATE_LIMIT_WAITS:
        if timezone.now() >= expires_at:
            raise CompletionError("Summary attempt expired.")
        report_article(
            on_event,
            article,
            "inference",
            "Waiting for the service to generate the summary.",
        )
        try:
            response = complete(messages(body), PROVIDER, RESPONSE_FORMAT)
        except CompletionError as exc:
            wait = retry_after(str(exc))
            if wait is None:
                raise
            if wait >= (expires_at - timezone.now()).total_seconds():
                raise CompletionError("Rate limit wait exceeds the summary reservation.") from None
            if waits + 1 == RATE_LIMIT_WAITS:
                break
            report_article(
                on_event,
                article,
                "inference_wait",
                f"Service busy. Retrying in {wait} s.",
                wait_seconds=wait,
            )
            time.sleep(wait)
            waits += 1
            continue
        report_article(
            on_event,
            article,
            "summary_validate",
            "Response received. Validating the summary.",
        )
        return summary_text(response)
    raise CompletionError("Groq rate limit persisted.")
