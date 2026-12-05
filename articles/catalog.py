from contextlib import contextmanager

from django.db import connection, transaction
from django.utils import timezone

from articles.canonical import CanonicalUrlError, normalize_url, page_canonical, same_registrable
from articles.models import Article
from collection.models import SearchResult
from summarization.models import ArticleSummary, ArticleText


@contextmanager
def catalog_write():
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [40501, 2])
        yield


def remember_article(*, title, source_name, url, discovered_at):
    if blank(title):
        raise CanonicalUrlError("title is empty")
    if blank(source_name):
        raise CanonicalUrlError("source_name is empty")
    canonical_url = normalize_url(url)
    return Article.objects.get_or_create(
        canonical_url=canonical_url,
        defaults={
            "title": title,
            "source_name": source_name,
            "url": url,
            "first_discovered_at": discovered_at,
        },
    )


def adopt_page_canonical(article, href, previous_published_at):
    target = page_canonical(href, article.url)
    if target is None:
        return article
    if not same_registrable(article.canonical_url, target):
        return article
    if target == article.canonical_url:
        return article
    existing = (
        Article.objects.select_for_update()
        .filter(canonical_url=target)
        .exclude(pk=article.pk)
        .first()
    )
    if existing is None:
        article.canonical_url = target
        article.save(update_fields=["canonical_url"])
        return article
    return merge_into(existing, article, previous_published_at)


def merge_into(keeper, duplicate, previous_published_at):
    keeper.first_discovered_at = min(keeper.first_discovered_at, duplicate.first_discovered_at)
    if keeper.published_at is None:
        keeper.published_at = duplicate.published_at or previous_published_at
    keeper.save(update_fields=["first_discovered_at", "published_at"])
    move_results(keeper, duplicate)
    move_preferred_record(ArticleText, keeper, duplicate, text_priority)
    move_preferred_record(ArticleSummary, keeper, duplicate, summary_priority)
    duplicate.delete()
    return keeper


def move_results(keeper, duplicate):
    for result in duplicate.search_results.all():
        clash = SearchResult.objects.filter(
            search_run_id=result.search_run_id, article=keeper
        ).first()
        if clash is not None:
            if result.position < clash.position:
                clash.position = result.position
                clash.raw_item = result.raw_item
                clash.save(update_fields=["position", "raw_item"])
            result.delete()
            continue
        result.article = keeper
        result.save(update_fields=["article"])


def move_preferred_record(model, keeper, duplicate, priority):
    records = model.objects.select_for_update()
    incoming = records.filter(article=duplicate).first()
    if incoming is None:
        return
    current = records.filter(article=keeper).first()
    if current is not None:
        if priority(current) >= priority(incoming):
            incoming.delete()
            return
        current.delete()
    incoming.article = keeper
    incoming.save(update_fields=["article"])


def text_priority(text):
    if text.status == ArticleText.Status.EXTRACTED and text.body.strip():
        if len(text.body) >= ArticleText.MINIMUM_SUMMARY_BODY:
            return 3
        return 2
    if text.status == ArticleText.Status.PENDING:
        return 1
    return 0


def summary_priority(summary):
    if summary.summary.strip():
        return 3
    if summary.status == ArticleSummary.Status.PROCESSING:
        deadline = timezone.now() - ArticleSummary.RESERVATION_PERIOD
        if summary.started_at is not None and summary.started_at > deadline:
            return 2
        if summary.attempt_count < ArticleSummary.MAX_ATTEMPTS:
            return 1
    if summary.status == ArticleSummary.Status.PENDING:
        return 1
    return 0


def blank(value):
    if not isinstance(value, str):
        return True
    if value.strip() == "":
        return True
    return False
