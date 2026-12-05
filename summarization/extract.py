from django.db.models import Q

from articles.catalog import adopt_page_canonical, catalog_write
from articles.models import Article
from summarization.models import ArticleText
from summarization.progress import READ_LABELS, report_article
from summarization.read import read_page


def extract_pending(now, on_event=None, article_ids=None):
    stored = []
    articles = Article.objects.filter(
        Q(text__isnull=True) | Q(text__status=ArticleText.Status.PENDING)
    ).order_by("id")
    if article_ids is not None:
        articles = articles.filter(pk__in=article_ids)
    articles = list(articles)
    total = len(articles)
    for index, article in enumerate(articles, start=1):
        report_article(
            on_event,
            article,
            "extraction",
            "Opening the article to extract text.",
            index=index,
            total=total,
        )
        text = store(article, read_page(article.url, article.title), now)
        if text is not None:
            stored.append(text)
            report_article(
                on_event,
                article,
                "extraction_result",
                READ_LABELS[text.status],
                status=text.status,
                index=index,
                total=total,
            )
    return stored


def store(article, reading, now):
    with catalog_write():
        current = Article.objects.select_for_update().filter(pk=article.pk).first()
        if current is None:
            return None
        previous_published_at = current.published_at
        save_reading(current, reading, now)
        kept = adopt_page_canonical(current, reading.canonical_href, previous_published_at)
        return ArticleText.objects.get(article=kept)


def save_reading(article, reading, now):
    text = ArticleText.objects.filter(article=article).first()
    if text is not None:
        if text.status == ArticleText.Status.EXTRACTED and text.body.strip():
            return
        if (
            text.status == ArticleText.Status.UNAVAILABLE
            and reading.status == ArticleText.Status.PENDING
        ):
            return
    extracted_at = None
    if reading.status != ArticleText.Status.PENDING:
        extracted_at = now
    ArticleText.objects.update_or_create(
        article=article,
        defaults={
            "body": reading.body,
            "status": reading.status,
            "error": reading.error,
            "extracted_at": extracted_at,
        },
    )
    confirm_published_at(article, reading)


def confirm_published_at(article, reading):
    if reading.status == ArticleText.Status.PENDING:
        return
    if article.published_at == reading.published_at:
        return
    article.published_at = reading.published_at
    article.save(update_fields=["published_at"])
