from django.utils import timezone

from collection.models import CollectionJob, CollectionJobEvent


def record_event(job, stage, message, detail=None, at=None):
    if at is None:
        at = timezone.now()
    if detail is None:
        detail = {}
    return CollectionJobEvent.objects.create(
        job=job,
        created_at=at,
        stage=stage,
        message=message[:512],
        detail=detail,
    )


def finish_job(job, status, error="", now=None):
    if now is None:
        now = timezone.now()
    job.status = status
    job.phase = CollectionJob.Phase.DONE
    job.finished_at = now
    job.error = error
    job.save(update_fields=["status", "phase", "finished_at", "error"])
    return job
