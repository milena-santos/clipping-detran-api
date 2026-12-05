from zoneinfo import ZoneInfo

from django.db import transaction

from collection.dispatch import publish_pending
from collection.models import MAX_DAILY_RUNS, CollectionJob, CollectionSchedule

SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def next_due_time(run_times, current_time, registered_times):
    if len(registered_times) >= MAX_DAILY_RUNS:
        return None
    if None in registered_times:
        return None
    for run_time in run_times:
        if run_time > current_time:
            break
        if run_time not in registered_times:
            return run_time
    return None


def start_if_due(now):
    local = now.astimezone(SAO_PAULO)
    day = local.date()
    with transaction.atomic():
        schedule = CollectionSchedule.objects.select_for_update().get(
            pk=CollectionSchedule.load().pk
        )
        if not schedule.run_times:
            return None
        registered_times = set(
            CollectionJob.objects.filter(scheduled_for=day).values_list("scheduled_time", flat=True)
        )
        run_time = next_due_time(schedule.run_times, local.strftime("%H:%M"), registered_times)
        if run_time is None:
            return None
        job = CollectionJob.objects.create(scheduled_for=day, scheduled_time=run_time)
        transaction.on_commit(lambda: publish_pending(job.pk))
        return job
