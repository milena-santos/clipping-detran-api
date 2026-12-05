from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase

from tests.summarization.fixtures import DEFAULT_EXECUTED_AT


class SummarizationCommandTests(SimpleTestCase):
    @patch(
        "summarization.management.commands.extract_texts.timezone.now",
        return_value=DEFAULT_EXECUTED_AT,
    )
    @patch("summarization.management.commands.extract_texts.extract_pending")
    def test_extract_command_reports_status_and_logs_unavailable_pages(self, extract, _clock):
        extract.return_value = [
            SimpleNamespace(article_id="one", status="extracted", error=""),
            SimpleNamespace(article_id="two", status="unavailable", error="Page unavailable."),
        ]
        output = StringIO()

        with self.assertLogs("clipping.command", level="ERROR") as logs:
            call_command("extract_texts", stdout=output)

        extract.assert_called_once_with(DEFAULT_EXECUTED_AT)
        self.assertEqual(output.getvalue().splitlines(), ["one extracted", "two unavailable"])
        self.assertEqual(len(logs.output), 1)
        self.assertIn("article two unavailable Page unavailable.", logs.output[0])

    @patch(
        "summarization.management.commands.summarize_pending.timezone.now",
        return_value=DEFAULT_EXECUTED_AT,
    )
    @patch("summarization.management.commands.summarize_pending.summarize_pending")
    def test_summary_command_reports_status_and_logs_failures(self, summarize, _clock):
        summarize.return_value = [
            SimpleNamespace(article_id="one", status="completed", last_error=""),
            SimpleNamespace(article_id="two", status="failed", last_error="Provider offline."),
        ]
        output = StringIO()

        with self.assertLogs("clipping.command", level="ERROR") as logs:
            call_command("summarize_pending", stdout=output)

        summarize.assert_called_once_with(DEFAULT_EXECUTED_AT)
        self.assertEqual(output.getvalue().splitlines(), ["one completed", "two failed"])
        self.assertEqual(len(logs.output), 1)
        self.assertIn("article two failed Provider offline.", logs.output[0])
