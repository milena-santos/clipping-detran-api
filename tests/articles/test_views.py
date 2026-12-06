import json
from datetime import UTC, datetime
from unittest.mock import patch

from django.test import TestCase
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from articles.models import Article
from articles.views import ArticlePagination
from tests.api import authenticated_client


def article(**overrides):
    values = {
        "title": "Detran-MG divulga novas orientações",
        "source_name": "Veículo de exemplo",
        "url": "https://example.com/noticia",
        "canonical_url": "https://example.com/noticia",
        "first_discovered_at": datetime(2026, 12, 3, 14, 0, tzinfo=UTC),
    }
    values.update(overrides)
    return Article.objects.create(**values)


def response_article_ids(response):
    ids = []
    for item in response.json()["results"]:
        ids.append(item["id"])
    return ids


class ArticleListTests(TestCase):
    def setUp(self):
        self.client, _, _ = authenticated_client()

    def test_lists_an_article_with_a_pending_summary(self):
        created = article()
        response = self.client.get("/api/v1/articles/")
        self.assertEqual(response.status_code, 200)
        body = response.json()["results"][0]
        self.assertEqual(body["id"], str(created.id))
        self.assertEqual(body["title"], created.title)
        self.assertEqual(body["source_name"], created.source_name)
        self.assertEqual(body["url"], created.url)
        self.assertEqual(body["first_discovered_at"], "2026-12-03T14:00:00Z")
        self.assertIsNone(body["summary"])
        self.assertEqual(body["summary_status"], "pending")

    def test_orders_by_discovery_descending(self):
        older = article(
            canonical_url="https://example.com/older",
            url="https://example.com/older",
            first_discovered_at=datetime(2026, 12, 2, 15, 0, tzinfo=UTC),
        )
        newer = article(
            canonical_url="https://example.com/newer",
            url="https://example.com/newer",
            first_discovered_at=datetime(2026, 12, 3, 15, 0, tzinfo=UTC),
        )
        response = self.client.get("/api/v1/articles/")
        ids = response_article_ids(response)
        self.assertEqual(ids, [str(newer.id), str(older.id)])

    def test_filters_discovery_by_the_sao_paulo_day(self):
        late_previous_day = article(
            canonical_url="https://example.com/late",
            url="https://example.com/late",
            first_discovered_at=datetime(2026, 12, 3, 1, 30, tzinfo=UTC),
        )
        same_day = article(
            canonical_url="https://example.com/day",
            url="https://example.com/day",
            first_discovered_at=datetime(2026, 12, 3, 14, 0, tzinfo=UTC),
        )
        response = self.client.get("/api/v1/articles/?first_discovered_on=2026-12-03")
        ids = response_article_ids(response)
        self.assertEqual(ids, [str(same_day.id)])
        self.assertNotIn(str(late_previous_day.id), ids)

    def test_pending_summary_status_keeps_the_article(self):
        created = article()
        pending = self.client.get("/api/v1/articles/?summary_status=pending")
        self.assertEqual(pending.json()["results"][0]["id"], str(created.id))
        completed = self.client.get("/api/v1/articles/?summary_status=completed")
        self.assertEqual(completed.json()["results"], [])

    def test_returns_a_completed_summary(self):
        from summarization.models import ArticleSummary

        created = article()
        ArticleSummary.objects.create(
            article=created,
            summary="O Detran-MG divulgou o calendário em novembro.",
            status="completed",
            attempt_count=1,
        )
        response = self.client.get("/api/v1/articles/")
        body = response.json()["results"][0]
        self.assertEqual(body["summary"], "O Detran-MG divulgou o calendário em novembro.")
        self.assertEqual(body["summary_status"], "completed")
        self.assertEqual(body["mention_status"], "unverified")
        pending = self.client.get("/api/v1/articles/?summary_status=pending")
        self.assertEqual(pending.json()["results"], [])

    def test_rejects_an_invalid_discovery_day(self):
        response = self.client.get("/api/v1/articles/?first_discovered_on=03-12-2026")
        self.assertEqual(response.status_code, 400)

    def test_logs_an_invalid_discovery_day(self):
        with self.assertLogs("clipping.api", level="ERROR") as logs:
            response = self.client.get("/api/v1/articles/?first_discovered_on=03-12-2026")
        self.assertEqual(response.status_code, 400)
        self.assertIn("GET /api/v1/articles/", logs.output[0])
        self.assertIn("400", logs.output[0])

    def test_paginates_twenty_per_page(self):
        for index in range(21):
            article(
                canonical_url=f"https://example.com/{index}",
                url=f"https://example.com/{index}",
                first_discovered_at=datetime(2026, 12, 3, 12, index, tzinfo=UTC),
            )
        first_page = self.client.get("/api/v1/articles/")
        self.assertEqual(len(first_page.json()["results"]), 20)
        self.assertEqual(first_page.json()["count"], 21)
        second_page = self.client.get("/api/v1/articles/?page=2")
        self.assertEqual(len(second_page.json()["results"]), 1)

    def test_caps_page_size_at_100(self):
        django_request = APIRequestFactory().get("/api/v1/articles/?page_size=500")
        request = Request(django_request)
        self.assertEqual(ArticlePagination().get_page_size(request), 100)


BODY = (
    "O Detran-MG divulgou o calendário do licenciamento para os veículos com placas finais 1, 2 e 3. "
    "O CRLV passa a valer em novembro e o órgão orienta o pagamento do IPVA antes da emissão do documento. "
    "A portaria confirma a data e o credenciamento segue no site do Detran-MG."
)
SUMMARY = "O Detran-MG divulgou o calendário do licenciamento. O CRLV passa a valer em novembro."


def extracted(created):
    from summarization.models import ArticleText

    return ArticleText.objects.create(
        article=created,
        body=BODY,
        status="extracted",
        error="",
        extracted_at=datetime(2026, 12, 4, 15, 0, tzinfo=UTC),
    )


class ArticleSummaryRunTests(TestCase):
    def setUp(self):
        self.client, _, _ = authenticated_client()

    @patch("articles.views.summarize_one")
    def test_get_reads_current_status_without_starting_generation(self, summarize_one):
        from summarization.models import ArticleSummary

        created = article()
        url = f"/api/v1/articles/{created.id}/summary/"
        self.assertEqual(self.client.get(url).json()["summary_status"], "pending")
        summary = ArticleSummary.objects.create(article=created, status="processing")
        self.assertEqual(self.client.get(url).json()["summary_status"], "processing")
        summary.status = "completed"
        summary.summary = SUMMARY
        summary.save(update_fields=["status", "summary"])
        self.assertEqual(self.client.get(url).json()["summary"], SUMMARY)
        summarize_one.assert_not_called()

    @patch("summarization.summarize.complete")
    def test_summarizes_only_that_article(self, complete):
        from summarization.models import ArticleSummary

        complete.return_value = json.dumps({"summary": SUMMARY})
        chosen = article()
        other = article(
            canonical_url="https://example.com/other",
            url="https://example.com/other",
        )
        extracted(chosen)
        extracted(other)
        response = self.client.post(f"/api/v1/articles/{chosen.id}/summary/")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["id"], str(chosen.id))
        self.assertEqual(body["summary"], SUMMARY)
        self.assertEqual(body["summary_status"], "completed")
        self.assertEqual(complete.call_count, 1)
        self.assertFalse(ArticleSummary.objects.filter(article=other).exists())

    @patch("summarization.summarize.complete", return_value=json.dumps({"summary": SUMMARY}))
    @patch("summarization.summarize.read_page")
    def test_reports_a_source_read_failure_and_can_retry(self, read_page, complete):
        from summarization.read import extracted as extracted_reading
        from summarization.read import pending

        created = article()
        read_page.side_effect = [
            pending("Connection timed out."),
            pending("Connection timed out."),
            pending("Connection timed out."),
            extracted_reading("Text " * 500),
        ]
        url = f"/api/v1/articles/{created.id}/summary/"

        failed = self.client.post(url)
        self.assertEqual(failed.status_code, 200)
        self.assertEqual(failed.json()["summary_status"], "pending")
        self.assertEqual(
            failed.json()["summary_error"], "Could not read the source page. Try again later."
        )
        complete.assert_not_called()
        self.assertEqual(read_page.call_count, 2)

        retried = self.client.post(url)
        self.assertEqual(retried.json()["summary_status"], "completed")
        self.assertIsNone(retried.json()["summary_error"])
        self.assertEqual(read_page.call_count, 4)
        complete.assert_called_once()

    def test_missing_article_is_not_found(self):
        response = self.client.post(
            "/api/v1/articles/00000000-0000-4000-8000-000000000000/summary/"
        )
        self.assertEqual(response.status_code, 404)

    @patch("summarization.summarize.complete")
    def test_runs_again_when_the_summary_is_completed(self, complete):
        from summarization.models import ArticleSummary

        complete.return_value = json.dumps({"summary": SUMMARY})
        created = article()
        extracted(created)
        ArticleSummary.objects.create(
            article=created,
            summary="Resumo antigo.",
            status="completed",
            attempt_count=1,
        )
        response = self.client.post(f"/api/v1/articles/{created.id}/summary/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"], SUMMARY)
        self.assertEqual(response.json()["summary_status"], "completed")
        self.assertEqual(complete.call_count, 1)
        stored = ArticleSummary.objects.get(article=created)
        self.assertEqual(stored.attempt_count, 1)

    @patch("summarization.summarize.complete", return_value='{"summary": ""}')
    def test_failed_manual_refresh_preserves_the_previous_summary(self, complete):
        from summarization.models import ArticleSummary

        created = article()
        extracted(created)
        ArticleSummary.objects.create(
            article=created,
            summary="Previous summary.",
            status="completed",
            model_name="previous-model",
            model_version="previous-version",
            attempt_count=3,
        )

        def reject_refresh(*args):
            listing = self.client.get("/api/v1/articles/")
            current = listing.json()["results"][0]
            self.assertEqual(current["summary_status"], "processing")
            self.assertEqual(current["summary"], "Previous summary.")
            return '{"summary": ""}'

        complete.side_effect = reject_refresh
        response = self.client.post(f"/api/v1/articles/{created.id}/summary/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"], "Previous summary.")
        self.assertEqual(response.json()["summary_status"], "completed")
        self.assertEqual(response.json()["summary_error"], "The model did not return a summary.")
        stored = ArticleSummary.objects.get(article=created)
        self.assertEqual(stored.attempt_count, 1)
        self.assertEqual(stored.model_name, "previous-model")
        self.assertEqual(stored.model_version, "previous-version")
        complete.assert_called_once()

    @patch("summarization.summarize.complete", return_value='{"summary": ""}')
    def test_manually_reopening_a_failed_summary_resets_its_attempt_budget(self, complete):
        from summarization.models import ArticleSummary

        created = article()
        extracted(created)
        ArticleSummary.objects.create(article=created, status="failed", attempt_count=3)
        response = self.client.post(f"/api/v1/articles/{created.id}/summary/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary_status"], "pending")
        self.assertEqual(ArticleSummary.objects.get(article=created).attempt_count, 1)
        complete.assert_called_once()
