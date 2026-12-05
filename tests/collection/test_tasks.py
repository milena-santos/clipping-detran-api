from datetime import UTC, datetime
from unittest.mock import Mock, patch

from django.test import TestCase

from collection.models import CollectionJob, CollectionJobEvent, SearchQuery, SearchRun
from collection.tasks import run_collection_job
from providers import SearchError
from summarization.models import ArticleSummary
from tests.api import authenticated_client
from tests.collection.fixtures import search_query


class RunCollectionJobTests(TestCase):
    @patch("collection.tasks.summarize_pending")
    @patch("collection.tasks.collect_active")
    def test_marks_succeeded_after_collect_and_summarize(self, collect_active, summarize_pending):
        job = CollectionJob.objects.create()
        collect_active.return_value = [SearchRun(status=SearchRun.Status.SUCCEEDED)]
        summarize_pending.return_value = []
        now = datetime(2026, 12, 4, 16, 0, tzinfo=UTC)
        with patch("collection.tasks.timezone.now", return_value=now):
            run_collection_job(str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, CollectionJob.Status.SUCCEEDED)
        self.assertEqual(job.phase, CollectionJob.Phase.DONE)
        self.assertEqual(job.collection_result["results_received"], 0)
        collect_active.assert_called_once()
        summarize_pending.assert_called_once()
        self.assertEqual(
            collect_active.call_args.kwargs["on_event"],
            summarize_pending.call_args.kwargs["on_event"],
        )

    @patch("collection.tasks.summarize_pending")
    @patch("collection.tasks.collect_active")
    def test_marks_failed_when_collect_raises(self, collect_active, summarize_pending):
        job = CollectionJob.objects.create()
        collect_active.side_effect = RuntimeError("SerpApi down")
        with self.assertRaises(RuntimeError):
            run_collection_job(str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, CollectionJob.Status.FAILED)
        self.assertEqual(job.error, "SerpApi down")
        self.assertIsNone(job.collection_result)
        summarize_pending.assert_not_called()

    @patch("collection.tasks.summarize_pending")
    def test_no_active_queries_still_processes_summary_backlog(self, summarize_pending):
        SearchQuery.objects.update(active=False)
        job = CollectionJob.objects.create()
        run_collection_job(str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, CollectionJob.Status.NO_ACTIVE_QUERIES)
        self.assertEqual(job.collection_result["queries_succeeded"], 0)
        self.assertEqual(job.collection_result["queries_failed"], 0)
        summarize_pending.assert_called_once()

    @patch("collection.tasks.summarize_pending")
    def test_partial_collection_counts_distinct_links_and_new_articles(self, summarize_pending):
        SearchQuery.objects.all().delete()
        item = {
            "title": "Detran-MG",
            "source": "Example",
            "link": "https://example.com/a",
            "raw": {},
        }
        outcome = {
            "parameters": [],
            "pages": [],
            "items": [item, {**item, "source": ""}],
            "result_count": 3,
        }
        offline = SearchError("Service unavailable")
        offline.result_count = 1
        for term in ("one", "two", "three"):
            search_query(term)

        def fetch(term, *_dates):
            if term == "three":
                raise offline
            return outcome

        for expected_new in (1, 0):
            job = CollectionJob.objects.create()
            with patch.dict("collection.collect.PROVIDERS", {"serpapi": fetch}):
                run_collection_job(str(job.id))
            job.refresh_from_db()
            self.assertEqual(job.status, CollectionJob.Status.PARTIAL)
            self.assertEqual(
                job.collection_result,
                {
                    "status": "partial",
                    "queries_succeeded": 2,
                    "queries_failed": 1,
                    "results_received": 7,
                    "articles_linked": 1,
                    "articles_new": expected_new,
                },
            )
        client, _, _ = authenticated_client()
        response = client.get(f"/api/v1/collections/{job.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "partial")
        self.assertEqual(response.json()["collection_result"], job.collection_result)

    @patch("collection.tasks.summarize_pending")
    def test_all_queries_failed_even_when_summary_backlog_runs(self, summarize_pending):
        SearchQuery.objects.all().delete()
        search_query("one")
        job = CollectionJob.objects.create()
        with patch.dict(
            "collection.collect.PROVIDERS", {"serpapi": Mock(side_effect=SearchError("down"))}
        ):
            run_collection_job(str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, CollectionJob.Status.FAILED)
        self.assertEqual(job.collection_result["status"], CollectionJob.Status.FAILED)
        self.assertEqual(job.collection_result["queries_failed"], 1)
        self.assertEqual(job.error, "All search queries failed.")
        summarize_pending.assert_called_once()

    @patch("collection.tasks.summarize_pending", side_effect=RuntimeError("Summary interrupted"))
    @patch("collection.tasks.collect_active")
    def test_keeps_collection_result_when_summary_raises(self, collect_active, summarize_pending):
        collect_active.return_value = [SearchRun(status=SearchRun.Status.SUCCEEDED)]
        job = CollectionJob.objects.create()
        with self.assertRaisesMessage(RuntimeError, "Summary interrupted"):
            run_collection_job(str(job.id))
        job.refresh_from_db()
        self.assertEqual(job.status, CollectionJob.Status.FAILED)
        self.assertEqual(job.collection_result["status"], CollectionJob.Status.SUCCEEDED)

    @patch("collection.tasks.summarize_pending")
    @patch("collection.tasks.collect_active")
    def test_records_events_from_on_event(self, collect_active, summarize_pending):
        job = CollectionJob.objects.create()

        def collect_side_effect(
            now, on=None, on_event=None, new_article_ids=None, subject_ids=None
        ):
            on_event("collect", "Detran-MG: buscando…", {"term": "Detran-MG"})
            on_event("collect", "Detran-MG: 2 resultados", {"result_count": 2})
            return []

        def summarize_side_effect(now, on_event=None, article_ids=None):
            on_event(
                "summarize", "resumindo https://example.com/n", {"url": "https://example.com/n"}
            )
            on_event(
                "summarize",
                "https://example.com/n: completed",
                {"status": ArticleSummary.Status.COMPLETED},
            )
            return []

        collect_active.side_effect = collect_side_effect
        summarize_pending.side_effect = summarize_side_effect
        run_collection_job(str(job.id))
        job.refresh_from_db()
        events = list(job.events.order_by("created_at", "id"))
        self.assertEqual(len(events), 7)
        self.assertEqual(events[0].stage, CollectionJobEvent.Stage.COLLECT)
        self.assertEqual(events[3].stage, CollectionJobEvent.Stage.SUMMARIZE)
        self.assertEqual(job.phase, CollectionJob.Phase.DONE)
