from datetime import UTC, date, datetime
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase

from collection.models import CollectionJob, CollectionSchedule, SearchRun

NOW = datetime(2026, 12, 4, 10, 31, tzinfo=UTC)


class CollectArticlesCommandTests(SimpleTestCase):
    @patch("collection.management.commands.collect_articles.timezone.now", return_value=NOW)
    @patch("collection.management.commands.collect_articles.collect_active")
    def test_reports_each_query_and_logs_only_failures(self, collect, _clock):
        query = SimpleNamespace(term="Detran-MG")
        collect.return_value = [
            SimpleNamespace(query=query, status=SearchRun.Status.SUCCEEDED, result_count=2),
            SimpleNamespace(
                query=query,
                status=SearchRun.Status.FAILED,
                result_count=0,
                id="failed-run",
                error="Provider offline.",
            ),
        ]
        output = StringIO()

        with self.assertLogs("clipping.command", level="ERROR") as logs:
            call_command("collect_articles", "--on", "2026-12-03", stdout=output)

        collect.assert_called_once_with(NOW, date(2026, 12, 3))
        self.assertEqual(
            output.getvalue().splitlines(), ["Detran-MG succeeded 2", "Detran-MG failed 0"]
        )
        self.assertEqual(len(logs.output), 1)
        self.assertIn("failed-run failed: Provider offline.", logs.output[0])

    @patch("collection.management.commands.collect_articles.timezone.now", return_value=NOW)
    @patch("collection.management.commands.collect_articles.collect_active", return_value=[])
    def test_defaults_to_the_current_collection_window(self, collect, _clock):
        call_command("collect_articles", stdout=StringIO())

        collect.assert_called_once_with(NOW, None)

    @patch("collection.management.commands.collect_articles.collect_active")
    def test_rejects_an_invalid_date_before_collecting(self, collect):
        with self.assertRaisesMessage(CommandError, "Invalid date."):
            call_command("collect_articles", "--on", "2026-02-31")

        collect.assert_not_called()


class ScheduledCollectionCommandTests(TestCase):
    @patch("collection.management.commands.run_scheduled_collection.timezone.now", return_value=NOW)
    @patch("collection.tasks.run_collection_job.apply_async")
    def test_registers_a_due_collection_and_skips_the_same_time_on_retry(self, publish, _clock):
        publish.return_value.id = "task-id"
        CollectionSchedule.objects.create(run_times=["07:30", "12:00"])
        output = StringIO()

        with self.captureOnCommitCallbacks(execute=True):
            call_command("run_scheduled_collection", stdout=output)
            call_command("run_scheduled_collection", stdout=output)

        job = CollectionJob.objects.get()
        self.assertEqual(job.scheduled_time, "07:30")
        self.assertEqual(output.getvalue().splitlines(), [f"registered {job.id}", "skipped"])
        publish.assert_called_once()
