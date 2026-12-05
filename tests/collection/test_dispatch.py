from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone
from kombu.exceptions import OperationalError

from collection.dispatch import PUBLICATION_WINDOW, RETRY_DELAY, request_manual_collection
from collection.models import CollectionJob, CollectionSchedule
from collection.schedule import start_if_due
from collection.tasks import check_schedule, run_collection_job


def concurrent_calls(action):
    ready = Barrier(2)

    def call():
        try:
            ready.wait(timeout=5)
            return action()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(call)
        second = executor.submit(call)
        return first.result(timeout=10), second.result(timeout=10)


class DispatchTests(TransactionTestCase):
    @patch("collection.tasks.run_collection_job.apply_async", return_value=Mock(id="sent"))
    def test_simultaneous_ticks_record_one_scheduled_job(self, publish):
        local = ZoneInfo("America/Sao_Paulo")
        now = datetime(2026, 12, 5, 7, 30, tzinfo=local)
        CollectionSchedule.objects.create(run_times=["07:30"])

        jobs = concurrent_calls(lambda: start_if_due(now))

        self.assertEqual(jobs.count(None), 1)
        self.assertEqual(CollectionJob.objects.get().scheduled_for, now.date())
        publish.assert_called_once()

    @patch("collection.tasks.run_collection_job.apply_async", return_value=Mock(id="sent"))
    def test_simultaneous_manual_requests_reuse_pending_job(self, publish):
        first, second = concurrent_calls(request_manual_collection)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(CollectionJob.objects.count(), 1)
        publish.assert_called_once()

    @patch("collection.tasks.run_collection_job.apply_async")
    def test_tick_recovers_a_job_after_broker_failure_and_republishes_if_still_pending(
        self, publish
    ):
        now = timezone.now()
        publish.side_effect = [
            OperationalError("Redis unavailable"),
            Mock(id="sent"),
            Mock(id="resent"),
        ]
        with patch("collection.dispatch.timezone.now", return_value=now):
            job = request_manual_collection()
            check_schedule()
        job.refresh_from_db()
        self.assertEqual(job.next_dispatch_at, now + RETRY_DELAY)
        self.assertEqual(job.celery_task_id, "")
        self.assertEqual(publish.call_count, 1)

        retry_at = now + RETRY_DELAY
        with patch("collection.dispatch.timezone.now", return_value=retry_at):
            check_schedule()
        job.refresh_from_db()
        self.assertEqual(job.next_dispatch_at, retry_at + PUBLICATION_WINDOW)
        self.assertEqual(job.celery_task_id, "sent")

        with patch("collection.dispatch.timezone.now", return_value=job.next_dispatch_at):
            check_schedule()
        job.refresh_from_db()
        self.assertEqual(job.celery_task_id, "resent")
        self.assertEqual(publish.call_count, 3)

    @patch("collection.tasks.summarize_pending")
    @patch("collection.tasks.collect_active", return_value=[])
    def test_repeated_delivery_does_not_run_collect_or_summarize_twice(self, collect, summarize):
        job = CollectionJob.objects.create()
        concurrent_calls(lambda: run_collection_job(str(job.pk)))
        run_collection_job(str(job.pk))
        job.refresh_from_db()
        self.assertEqual(job.status, CollectionJob.Status.NO_ACTIVE_QUERIES)
        collect.assert_called_once()
        summarize.assert_called_once()
