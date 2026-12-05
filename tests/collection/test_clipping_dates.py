from datetime import UTC, date, datetime
from unittest.mock import Mock, patch

from django.test import TestCase

from collection.models import SearchQuery, SearchSubject
from collection.tasks import run_collection_job
from providers.google_dates import google_result_date
from tests.api import authenticated_client


class ClippingDateTests(TestCase):
    def test_manual_search_uses_the_requested_day_and_preserves_undated_results(self):
        client, _, _ = authenticated_client()
        subject = SearchSubject.objects.create(name="Transport")
        SearchQuery.objects.create(
            term="Transport", subject=subject, provider="serpapi", active=True, lookback_days=7
        )
        search_day = date(2026, 11, 29)
        started_at = datetime(2026, 12, 5, 15, tzinfo=UTC)
        fetch = Mock(
            return_value={
                "items": [
                    {
                        "title": "Transport update",
                        "source": "Example",
                        "link": "https://example.com/dated",
                        "raw": {"date": "29 de nov. de 2026"},
                    },
                    {
                        "title": "Undated report",
                        "source": "Example",
                        "link": "https://example.com/undated",
                        "raw": {},
                    },
                ],
                "pages": [],
                "parameters": {},
                "result_count": 2,
            }
        )
        with patch("django.utils.timezone.now", return_value=started_at):
            future = client.post(
                "/api/v1/collections/", {"requested_date": "2026-12-06"}, format="json"
            )
            self.assertEqual(future.status_code, 400)
            accepted = client.post(
                "/api/v1/collections/",
                {"requested_date": search_day.isoformat(), "subject_ids": [str(subject.pk)]},
                format="json",
            )
            self.assertEqual(accepted.status_code, 202)
            job_id = accepted.json()["id"]
            with (
                patch.dict("collection.collect.PROVIDERS", {"serpapi": fetch}),
                patch("collection.tasks.summarize_pending"),
            ):
                run_collection_job(job_id)

        fetch.assert_called_once_with("Transport", search_day, search_day)
        response = client.get("/api/v1/articles/", {"clipping_on": search_day.isoformat()})
        self.assertEqual(response.status_code, 200)
        rows = response.json()["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["search_result_date"], search_day.isoformat())
        self.assertNotIn("published_at", rows[0])
        self.assertEqual(rows[0]["first_discovered_at"], "2026-12-05T15:00:00Z")

        response = client.get("/api/v1/articles/", {"collection_job_id": job_id})
        rows = {row["title"]: row["search_result_date"] for row in response.json()["results"]}
        self.assertEqual(rows, {"Transport update": search_day.isoformat(), "Undated report": None})

    def test_google_date_uses_sao_paulo_time_and_leaves_coarse_dates_unknown(self):
        observed = datetime(2026, 12, 6, 3, 30, tzinfo=UTC)
        self.assertEqual(google_result_date("1 hour ago", observed), date(2026, 12, 5))
        self.assertIsNone(google_result_date("2 months ago", observed))
        self.assertIsNone(google_result_date("2026-12-07", observed))
