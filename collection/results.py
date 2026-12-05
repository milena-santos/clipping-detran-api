from collection.models import CollectionJob, SearchResult, SearchRun


def collection_result(runs, new_article_ids):
    succeeded = 0
    results_received = 0
    run_ids = []
    for run in runs:
        if run.status == SearchRun.Status.SUCCEEDED:
            succeeded += 1
        results_received += run.result_count
        run_ids.append(run.pk)
    failed = len(runs) - succeeded
    if not runs:
        status = CollectionJob.Status.NO_ACTIVE_QUERIES
    elif not succeeded:
        status = CollectionJob.Status.FAILED
    elif failed:
        status = CollectionJob.Status.PARTIAL
    else:
        status = CollectionJob.Status.SUCCEEDED

    linked_articles = (
        SearchResult.objects.filter(search_run_id__in=run_ids)
        .order_by()
        .values("article_id")
        .distinct()
        .count()
    )
    return {
        "status": status,
        "queries_succeeded": succeeded,
        "queries_failed": failed,
        "results_received": results_received,
        "articles_linked": linked_articles,
        "articles_new": len(new_article_ids),
    }


def scoped_article_ids(subject_ids):
    if not subject_ids:
        return None
    return SearchResult.objects.filter(search_run__query__subject_id__in=subject_ids).values(
        "article_id"
    )
