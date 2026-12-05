from celery import shared_task
from django.utils import timezone

from collection.collect import collect_active
from collection.models import CollectionJob
from collection.progress import finish_job, record_event
from collection.results import collection_result, scoped_article_ids
from summarization.summarize import summarize_pending


@shared_task(name="collection.run_collection_job")
def run_collection_job(job_id):
    now = timezone.now()
    claimed = CollectionJob.objects.filter(pk=job_id, status=CollectionJob.Status.PENDING).update(
        status=CollectionJob.Status.RUNNING,
        phase=CollectionJob.Phase.COLLECTING,
        started_at=now,
    )
    if not claimed:
        return str(job_id)
    job = CollectionJob.objects.get(pk=job_id)

    def on_event(stage, message, detail=None):
        record_event(job, stage, message, detail)

    try:
        on_event("collect", "Worker started the run. Checking scope.", {"step": "start"})
        new_article_ids = set()
        runs = collect_active(
            now,
            on=job.requested_date,
            on_event=on_event,
            new_article_ids=new_article_ids,
            subject_ids=job.subject_ids,
        )
        job.collection_result = collection_result(runs, new_article_ids)
        job.phase = CollectionJob.Phase.SUMMARIZING
        job.save(update_fields=["collection_result", "phase"])
        on_event(
            "summarize",
            "Searches finished. Checking pending text and summaries.",
            {"step": "summarize"},
        )
        summarize_pending(now, on_event=on_event, article_ids=scoped_article_ids(job.subject_ids))
    except Exception as exc:
        finish_job(job, CollectionJob.Status.FAILED, str(exc))
        raise
    status = job.collection_result["status"]
    error = ""
    if status == CollectionJob.Status.FAILED:
        error = "All search queries failed."
    on_event("collect", "Run finished. Counts recorded.", {"step": "done", "status": status})
    finish_job(job, status, error)
    return str(job.id)


@shared_task(name="collection.check_schedule")
def check_schedule():
    from collection.dispatch import recover_pending
    from collection.schedule import start_if_due

    recover_pending()
    job = start_if_due(timezone.now())
    if job is None:
        return None
    return str(job.id)
