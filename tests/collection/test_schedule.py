from datetime import date, datetime
from unittest.mock import MagicMock, patch
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings

from collection.models import CollectionJob, CollectionSchedule
from collection.schedule import next_due_time, start_if_due
from collection.tasks import check_schedule

SAO_PAULO = ZoneInfo("America/Sao_Paulo")


class ScheduleDueTests(TestCase):
    def test_selects_only_times_due_and_not_registered(self):
        times = ["07:30", "12:00", "17:00"]
        self.assertIsNone(next_due_time(times, "07:29", set()))
        self.assertEqual(next_due_time(times, "07:30", set()), "07:30")
        self.assertEqual(next_due_time(times, "13:00", {"07:30"}), "12:00")
        self.assertIsNone(next_due_time(times, "13:00", {"07:30", "12:00"}))

    def test_daily_limit_survives_edits(self):
        self.assertIsNone(next_due_time(["19:00"], "20:00", {"07:30", "12:00", "17:00"}))


class StartIfDueTests(TestCase):
    @patch("collection.tasks.run_collection_job.apply_async")
    def test_skips_when_not_due(self, publish):
        CollectionSchedule.objects.create(run_times=["07:30"])
        now = datetime(2026, 12, 4, 7, 0, tzinfo=SAO_PAULO)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertIsNone(start_if_due(now))
        publish.assert_not_called()
        self.assertEqual(CollectionJob.objects.count(), 0)

    @patch("collection.tasks.run_collection_job.apply_async")
    def test_enqueues_once_for_each_time(self, publish):
        CollectionSchedule.objects.create(run_times=["07:30", "12:00", "17:00"])
        publish.return_value = MagicMock(id="celery-task-id")
        now = datetime(2026, 12, 4, 7, 30, tzinfo=SAO_PAULO)
        with self.captureOnCommitCallbacks(execute=True):
            job = start_if_due(now)
        self.assertIsNotNone(job)
        publish.assert_called_once_with(args=(str(job.id),), retry=False, ignore_result=True)
        job.refresh_from_db()
        self.assertEqual(job.celery_task_id, "celery-task-id")
        self.assertEqual(job.scheduled_for, date(2026, 12, 4))
        self.assertEqual(job.scheduled_time, "07:30")
        self.assertIsNone(start_if_due(now))
        publish.assert_called_once()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(start_if_due(now.replace(hour=12)).scheduled_time, "12:00")
            self.assertEqual(start_if_due(now.replace(hour=17)).scheduled_time, "17:00")
            self.assertIsNone(start_if_due(now.replace(hour=18)))
            self.assertEqual(start_if_due(now.replace(day=5)).scheduled_time, "07:30")
        self.assertEqual(CollectionJob.objects.count(), 4)


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class CheckScheduleTaskTests(TestCase):
    @patch("collection.schedule.start_if_due")
    def test_returns_none_when_not_due(self, start):
        start.return_value = None
        self.assertIsNone(check_schedule())

    @patch("collection.schedule.start_if_due")
    def test_returns_job_id_when_due(self, start):
        job = CollectionJob.objects.create()
        start.return_value = job
        self.assertEqual(check_schedule(), str(job.id))
