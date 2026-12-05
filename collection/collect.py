from django.utils import timezone

from articles.canonical import CanonicalUrlError
from articles.catalog import catalog_write, remember_article
from articles.icon_cache import register_sources
from collection.models import SearchQuery, SearchResult, SearchRun
from collection.window import SAO_PAULO, search_window
from providers import PROVIDERS, SearchError
from providers.google_dates import google_result_date


def collect_active(now, on=None, on_event=None, new_article_ids=None, subject_ids=None):
    runs = []
    queries = (
        SearchQuery.objects.filter(active=True)
        .select_related("subject")
        .order_by("subject__name", "term", "id")
    )
    if subject_ids:
        queries = queries.filter(subject_id__in=subject_ids)
    if on_event is not None:
        on_event("collect", f"Active queries in scope: {queries.count()}.", {"step": "scope"})
    for query in queries:
        if on_event is not None:
            on_event(
                "collect",
                f"{query.subject.name} / {query.term}: preparing the search window.",
                {"query_id": str(query.id), "term": query.term, "step": "query"},
            )
        run = collect_query(query, now, on, new_article_ids, on_event)
        if on_event is not None:
            if run.status == SearchRun.Status.FAILED:
                on_event(
                    "collect",
                    f"{query.term}: search failed. {run.error}",
                    {
                        "query_id": str(query.id),
                        "term": query.term,
                        "status": run.status,
                    },
                )
            if run.status == SearchRun.Status.SUCCEEDED:
                on_event(
                    "collect",
                    f"{query.term}: {run.result_count} results",
                    {
                        "query_id": str(query.id),
                        "term": query.term,
                        "status": run.status,
                        "result_count": run.result_count,
                    },
                )
        runs.append(run)
    return runs


def collect_query(query, now, on, new_article_ids=None, on_event=None):
    lookback_days = query.lookback_days
    if on is not None:
        lookback_days = 0
    start, end, end_day = search_window(lookback_days, now, on)
    run = SearchRun.objects.create(
        query=query,
        started_at=now,
        window_start=start,
        window_end=end,
    )
    fetch = PROVIDERS.get(query.provider)
    if fetch is None:
        return fail(run, "Unsupported provider.", [], [])
    if on_event is not None:
        on_event(
            "collect",
            f"{query.term}: querying {query.provider} from {start.date()} to {end_day}.",
            {"step": "provider"},
        )
    try:
        outcome = fetch(query.term, start.astimezone(SAO_PAULO).date(), end_day)
    except SearchError as exc:
        return fail(run, str(exc), exc.parameters, exc.pages, exc.result_count)
    if on_event is not None:
        on_event(
            "collect",
            f"{query.term}: {len(outcome['pages'])} page(s) received. Validating and linking URLs.",
            {"step": "validate"},
        )
    with catalog_write():
        store_items(run, outcome["items"], now, new_article_ids)
    run.request_parameters = outcome["parameters"]
    run.raw_response = {"pages": outcome["pages"]}
    run.result_count = outcome["result_count"]
    run.status = SearchRun.Status.SUCCEEDED
    run.finished_at = timezone.now()
    run.save()
    return run


def store_items(run, items, discovered_at, new_article_ids=None):
    position = 0
    source_urls = set()
    for item in items:
        position += 1
        try:
            article, created = remember_article(
                title=item["title"],
                source_name=item["source"],
                url=item["link"],
                discovered_at=discovered_at,
            )
        except CanonicalUrlError:
            continue
        source_urls.add(article.url)
        SearchResult.objects.get_or_create(
            search_run=run,
            article=article,
            defaults={
                "position": position,
                "raw_item": item["raw"],
                "search_result_date": google_result_date(item["raw"].get("date"), run.started_at),
            },
        )
        if created and new_article_ids is not None:
            new_article_ids.add(article.pk)
    register_sources(source_urls)


def fail(run, message, parameters, pages, result_count=0):
    run.request_parameters = parameters
    if pages:
        run.raw_response = {"pages": pages}
    run.status = SearchRun.Status.FAILED
    run.result_count = result_count
    run.error = message
    run.finished_at = timezone.now()
    run.save()
    return run
