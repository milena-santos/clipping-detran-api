import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from unittest.mock import patch

from django.db import connections
from django.test import TestCase, TransactionTestCase

from llm.errors import CompletionError
from llm.groq import Groq
from summarization.models import ArticleSummary
from summarization.summarize import MAX_ATTEMPTS, PROCESSING_PERIOD, summarize_pending
from tests.api import authenticated_client
from tests.summarization.fixtures import article as make_article
from tests.summarization.fixtures import extracted_text

NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
BODY = (
    "O Detran-MG divulgou o calendário do licenciamento para os veículos com placas finais 1, 2 e 3. "
    "O CRLV passa a valer em novembro e o órgão orienta o pagamento do IPVA antes da emissão do documento. "
    "A portaria confirma a data e o credenciamento segue no site do Detran-MG."
)
SUMMARY = (
    "O Detran-MG divulgou o calendário do licenciamento. "
    "O CRLV passa a valer em novembro para as placas finais 1, 2 e 3."
)


def replied(summary):
    return json.dumps({"summary": summary})


def article():
    return make_article(discovered_at=NOW)


def extracted(created, body=BODY, status="extracted", error=""):
    return extracted_text(created, body=body, status=status, error=error, at=NOW)


class SummarizePendingTests(TestCase):
    def setUp(self):
        clock = patch("summarization.summarize.timezone.now", return_value=NOW)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch("summarization.summarize.complete", return_value=replied(SUMMARY))
    def test_stores_the_summary_and_does_not_call_again(self, complete, _extract):
        extracted(article())
        first = summarize_pending(NOW)
        second = summarize_pending(NOW)
        self.assertEqual(first[0].status, ArticleSummary.Status.COMPLETED)
        self.assertEqual(first[0].summary, SUMMARY)
        self.assertEqual(first[0].model_name, Groq.model)
        self.assertEqual(first[0].attempt_count, 1)
        self.assertEqual(second, [])
        self.assertEqual(complete.call_count, 1)
        self.assertEqual(complete.call_args.args[1], "groq")
        self.assertEqual(complete.call_args.args[2]["type"], "json_schema")

    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch("summarization.summarize.complete")
    def test_leaves_a_short_page_unavailable(self, complete, _extract):
        extracted(article(), body="Sem matéria.")
        stored = summarize_pending(NOW)
        self.assertEqual(stored[0].status, ArticleSummary.Status.UNAVAILABLE)
        self.assertEqual(stored[0].last_error, "Page has no article text.")
        self.assertEqual(stored[0].attempt_count, 0)
        complete.assert_not_called()

    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch("summarization.summarize.complete", return_value=replied(""))
    def test_rejects_an_empty_summary_until_the_third_failure(self, complete, _extract):
        extracted(article())
        first = summarize_pending(NOW)[0]
        second = summarize_pending(NOW)[0]
        third = summarize_pending(NOW)[0]
        fourth = summarize_pending(NOW)
        self.assertEqual(first.status, ArticleSummary.Status.PENDING)
        self.assertEqual(first.last_error, "The model did not return a summary.")
        self.assertEqual(first.attempt_count, 1)
        self.assertEqual(second.attempt_count, 2)
        self.assertEqual(third.status, ArticleSummary.Status.FAILED)
        self.assertEqual(third.attempt_count, 3)
        self.assertEqual(third.summary, "")
        self.assertEqual(fourth, [])
        self.assertEqual(complete.call_count, 3)

    @patch("summarization.summarize.time.sleep")
    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch(
        "summarization.summarize.complete",
        side_effect=[CompletionError("try again in 0.2s"), replied(SUMMARY)],
    )
    def test_waits_out_a_rate_limit_without_an_extra_attempt(self, complete, _extract, sleep):
        created = article()
        extracted(created)
        events = []

        def record(stage, message, detail):
            events.append(detail)

        stored = summarize_pending(NOW, on_event=record)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.COMPLETED)
        self.assertEqual(stored.attempt_count, 1)
        sleep.assert_called_once_with(1)
        self.assertEqual(complete.call_count, 2)
        steps = []
        for event in events:
            self.assertEqual(event["title"], created.title)
            steps.append(event["step"])
        self.assertEqual(
            steps,
            [
                "summary_check",
                "inference",
                "inference_wait",
                "inference",
                "summary_validate",
                "summary_result",
            ],
        )
        self.assertEqual(events[2]["wait_seconds"], 1)
        self.assertEqual(events[-1]["index"], 1)
        self.assertEqual(events[-1]["total"], 1)

    @patch("summarization.summarize.time.sleep")
    @patch("summarization.summarize.complete", side_effect=CompletionError("try again in 901s"))
    def test_does_not_wait_for_a_rate_limit_beyond_the_reservation(self, complete, sleep):
        extracted(article())
        stored = summarize_pending(NOW)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.PENDING)
        self.assertEqual(stored.last_error, "Rate limit wait exceeds the summary reservation.")
        sleep.assert_not_called()
        complete.assert_called_once()

    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch("summarization.summarize.complete", return_value=replied(SUMMARY))
    def test_leaves_a_fresh_processing_row_alone(self, complete, _extract):
        created = article()
        extracted(created)
        ArticleSummary.objects.create(
            article=created,
            status=ArticleSummary.Status.PROCESSING,
            started_at=NOW,
            attempt_count=1,
        )
        self.assertEqual(summarize_pending(NOW), [])
        complete.assert_not_called()

    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch("summarization.summarize.complete", return_value=replied(SUMMARY))
    def test_retries_processing_after_fifteen_minutes(self, _complete, _extract):
        created = article()
        extracted(created)
        ArticleSummary.objects.create(
            article=created,
            status=ArticleSummary.Status.PROCESSING,
            started_at=NOW - timedelta(minutes=16),
            attempt_count=1,
        )
        stored = summarize_pending(NOW)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.COMPLETED)
        self.assertEqual(stored.attempt_count, 2)

    @patch("summarization.summarize.complete")
    def test_expired_final_reservation_does_not_invoke_the_model_again(self, complete):
        created = article()
        extracted(created)
        ArticleSummary.objects.create(
            article=created,
            status=ArticleSummary.Status.PROCESSING,
            started_at=NOW - PROCESSING_PERIOD,
            attempt_count=MAX_ATTEMPTS,
        )
        stored = summarize_pending(NOW)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.FAILED)
        self.assertEqual(stored.attempt_count, MAX_ATTEMPTS)
        self.assertEqual(stored.last_error, "Summary attempt expired.")
        complete.assert_not_called()

    @patch("summarization.summarize.complete")
    def test_reservation_uses_the_current_time_after_a_long_batch(self, complete):
        created = article()
        extracted(created)
        later = NOW + timedelta(hours=1)
        self.clock.return_value = later

        def answer(*args):
            reserved = ArticleSummary.objects.get(article=created)
            self.assertEqual(reserved.started_at, later)
            self.assertEqual(reserved.status, ArticleSummary.Status.PROCESSING)
            self.assertEqual(summarize_pending(NOW), [])
            return replied(SUMMARY)

        complete.side_effect = answer
        stored = summarize_pending(NOW)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.COMPLETED)
        complete.assert_called_once()

    @patch("summarization.summarize.complete")
    def test_late_result_cannot_overwrite_the_attempt_that_replaced_it(self, complete):
        created = article()
        extracted(created)

        def answer(*args):
            complete.side_effect = None
            complete.return_value = replied(SUMMARY)
            self.clock.return_value = NOW + PROCESSING_PERIOD
            refreshed = summarize_pending(NOW)[0]
            self.assertEqual(refreshed.summary, SUMMARY)
            return replied("Late response.")

        complete.side_effect = answer
        stored = summarize_pending(NOW)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.COMPLETED)
        self.assertEqual(stored.summary, SUMMARY)
        self.assertEqual(stored.attempt_count, 2)
        self.assertIsNone(stored.reservation_id)
        self.assertEqual(complete.call_count, 2)

    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch("summarization.summarize.complete")
    def test_copies_an_unavailable_page(self, complete, _extract):
        extracted(article(), body="", status="unavailable", error="HTTP 406")
        stored = summarize_pending(NOW)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.UNAVAILABLE)
        self.assertEqual(stored.last_error, "HTTP 406")
        complete.assert_not_called()

    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch("summarization.summarize.complete", return_value='{"summary": null}')
    def test_marks_a_null_summary_as_unavailable(self, _complete, _extract):
        extracted(article())
        stored = summarize_pending(NOW)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.UNAVAILABLE)
        self.assertEqual(stored.summary, "")
        self.assertEqual(stored.last_error, "")

    @patch("summarization.summarize.extract_pending", return_value=[])
    @patch(
        "summarization.summarize.complete", return_value="Desculpe, preciso do texto da matéria."
    )
    def test_rejects_text_that_is_not_the_summary_object(self, _complete, _extract):
        extracted(article())
        stored = summarize_pending(NOW)[0]
        self.assertEqual(stored.status, ArticleSummary.Status.PENDING)
        self.assertEqual(stored.last_error, "The model did not return a summary.")
        self.assertEqual(stored.summary, "")


class SummaryReservationConcurrencyTests(TransactionTestCase):
    @patch("summarization.summarize.complete")
    def test_api_reuses_worker_reservation_while_the_model_is_running(self, complete):
        created = article()
        extracted(created)
        model_started = Event()
        release_model = Event()

        def answer(*args):
            model_started.set()
            if not release_model.wait(timeout=10):
                raise RuntimeError("Timed out waiting to release the model.")
            return replied(SUMMARY)

        def run_worker():
            try:
                summarize_pending(NOW)
            finally:
                connections.close_all()

        complete.side_effect = answer
        client, _, _ = authenticated_client()
        with ThreadPoolExecutor(max_workers=1) as executor:
            worker = executor.submit(run_worker)
            try:
                self.assertTrue(model_started.wait(timeout=10))
                response = client.post(f"/api/v1/articles/{created.id}/summary/")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["summary_status"], "processing")
            finally:
                release_model.set()
            worker.result(timeout=10)

        self.assertEqual(ArticleSummary.objects.get(article=created).summary, SUMMARY)
        complete.assert_called_once()
