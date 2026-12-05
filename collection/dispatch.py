import logging
from datetime import timedelta

from django.db import connection, transaction
from django.db.models import F, Q
from django.utils import timezone
from kombu.exceptions import OperationalError

from collection.models import CollectionJob

logger = logging.getLogger(__name__)

PUBLICATION_WINDOW = timedelta(minutes=5)
RETRY_DELAY = timedelta(minutes=1)
BATCH_SIZE = 100


def request_manual_collection(subject_ids=None, requested_date=None):
    subject_ids = subject_ids or []
    with transaction.atomic():
        # Serialize check-and-create across API processes, even before the first job exists.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [40501, 1])
        job = (
            CollectionJob.objects.filter(
                scheduled_for__isnull=True,
                subject_ids=subject_ids,
                requested_date=requested_date,
                status__in=[CollectionJob.Status.PENDING, CollectionJob.Status.RUNNING],
            )
            .order_by(F("started_at").asc(nulls_last=True), "pk")
            .first()
        )
        if job is None:
            job = CollectionJob.objects.create(
                subject_ids=subject_ids, requested_date=requested_date
            )
        transaction.on_commit(lambda: publish_pending(job.pk))
    return job


def dispatchable(now):
    return CollectionJob.objects.filter(status=CollectionJob.Status.PENDING).filter(
        Q(next_dispatch_at__isnull=True) | Q(next_dispatch_at__lte=now)
    )


def publish_pending(job_id):
    from collection.tasks import run_collection_job

    now = timezone.now()
    reserved_until = now + PUBLICATION_WINDOW
    if not dispatchable(now).filter(pk=job_id).update(next_dispatch_at=reserved_until):
        return True

    reservation = CollectionJob.objects.filter(pk=job_id, next_dispatch_at=reserved_until)
    try:
        result = run_collection_job.apply_async(
            args=(str(job_id),), retry=False, ignore_result=True
        )
    except OperationalError:
        reservation.filter(status=CollectionJob.Status.PENDING).update(
            next_dispatch_at=timezone.now() + RETRY_DELAY
        )
        logger.warning("Could not publish collection job %s. The scheduler will retry.", job_id)
        return False
    reservation.update(celery_task_id=result.id or "")
    return True


def recover_pending():
    job_ids = (
        dispatchable(timezone.now())
        .order_by(F("next_dispatch_at").asc(nulls_first=True), "pk")
        .values_list("pk", flat=True)[:BATCH_SIZE]
    )
    for job_id in list(job_ids):
        if not publish_pending(job_id):
            break
