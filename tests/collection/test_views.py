from datetime import UTC
from unittest.mock import MagicMock, patch

from django.test import TestCase

from collection.models import CollectionJob, CollectionSchedule, SearchQuery, SearchSubject
from tests.api import authenticated_client
from tests.collection.fixtures import search_query


class SearchQueryApiTests(TestCase):
    def setUp(self):
        self.client, _, _ = authenticated_client()
        self.query = search_query("Detran-MG")

    def test_lists_queries(self):
        response = self.client.get("/api/v1/search-queries/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            {
                "id": str(self.query.pk),
                "term": "Detran-MG",
                "active": True,
                "verify_mention": True,
                "subject": str(self.query.subject_id),
                "provider": "serpapi",
                "lookback_days": 7,
            },
            response.json(),
        )

    def test_turns_a_query_off(self):
        response = self.client.patch(
            f"/api/v1/search-queries/{self.query.id}/",
            {"active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["active"], False)
        self.query.refresh_from_db()
        self.assertEqual(self.query.active, False)

    def test_updates_mention_eligibility_without_disabling_search(self):
        response = self.client.patch(
            f"/api/v1/search-queries/{self.query.pk}/",
            {"verify_mention": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.query.refresh_from_db()
        self.assertTrue(self.query.active)
        self.assertFalse(self.query.verify_mention)

    def test_rejects_a_patch_without_settings(self):
        response = self.client.patch(
            f"/api/v1/search-queries/{self.query.id}/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_creates_a_query(self):
        response = self.client.post(
            "/api/v1/search-queries/",
            {"term": "  Detran mineiro  ", "subject": str(self.query.subject_id)},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["term"], "Detran mineiro")
        self.assertEqual(body["active"], True)
        self.assertEqual(body["provider"], "serpapi")
        self.assertEqual(body["lookback_days"], 7)
        self.assertTrue(SearchQuery.objects.filter(term="Detran mineiro").exists())

    def test_uses_the_registered_subject_name_to_set_mention_eligibility(self):
        subject = SearchSubject.objects.create(name="Procon-SP")
        for term, expected in (("Procon", False), ("Procon SP", True), ("Procon paulista", True)):
            with self.subTest(term=term):
                response = self.client.post(
                    "/api/v1/search-queries/",
                    {"subject": str(subject.pk), "term": term},
                    format="json",
                )
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.json()["verify_mention"], expected)

    def test_rejects_duplicate_term(self):
        response = self.client.post(
            "/api/v1/search-queries/",
            {"term": "detran-mg", "subject": str(self.query.subject_id)},
            format="json",
        )
        self.assertEqual(response.status_code, 400)


class CollectionRunApiTests(TestCase):
    def setUp(self):
        self.client, _, _ = authenticated_client()

    @patch("collection.tasks.run_collection_job.apply_async")
    def test_enqueues_a_job_and_reuses_it_on_repeated_post(self, publish):
        publish.return_value = MagicMock(id="celery-task-id")
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/api/v1/collections/")
        self.assertEqual(response.status_code, 202)
        body = response.json()
        job = CollectionJob.objects.get()
        self.assertEqual(body["id"], str(job.id))
        self.assertEqual(body["status"], CollectionJob.Status.PENDING)
        self.assertEqual(body["phase"], CollectionJob.Phase.QUEUED)
        self.assertIn("progress", body["message"])
        self.assertEqual(job.celery_task_id, "celery-task-id")
        with self.captureOnCommitCallbacks(execute=True):
            repeated = self.client.post("/api/v1/collections/")
        self.assertEqual(repeated.status_code, 202)
        self.assertEqual(repeated.json()["id"], body["id"])
        self.assertEqual(CollectionJob.objects.count(), 1)
        publish.assert_called_once_with(args=(str(job.id),), retry=False, ignore_result=True)

    @patch("collection.tasks.run_collection_job.apply_async", return_value=MagicMock(id="next"))
    def test_reuses_running_manual_job_and_creates_another_after_it_finishes(self, publish):
        job = CollectionJob.objects.create(
            status=CollectionJob.Status.RUNNING, phase=CollectionJob.Phase.COLLECTING
        )
        with self.captureOnCommitCallbacks(execute=True):
            running = self.client.post("/api/v1/collections/")
        self.assertEqual(running.json()["id"], str(job.id))
        self.assertEqual(running.json()["status"], CollectionJob.Status.RUNNING)
        publish.assert_not_called()

        CollectionJob.objects.filter(pk=job.pk).update(
            status=CollectionJob.Status.SUCCEEDED, phase=CollectionJob.Phase.DONE
        )
        with self.captureOnCommitCallbacks(execute=True):
            next_round = self.client.post("/api/v1/collections/")
        self.assertEqual(next_round.status_code, 202)
        self.assertNotEqual(next_round.json()["id"], str(job.id))
        publish.assert_called_once()

    def test_reads_job_progress(self):
        from datetime import datetime

        from collection.models import CollectionJobEvent
        from collection.progress import record_event

        job = CollectionJob.objects.create(
            status=CollectionJob.Status.RUNNING,
            phase=CollectionJob.Phase.COLLECTING,
            started_at=datetime(2026, 12, 4, 16, 0, tzinfo=UTC),
        )
        record_event(
            job,
            CollectionJobEvent.Stage.COLLECT,
            "Detran-MG: buscando…",
            detail={"term": "Detran-MG"},
            at=datetime(2026, 12, 4, 16, 0, 1, tzinfo=UTC),
        )
        response = self.client.get(f"/api/v1/collections/{job.id}/")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["id"], str(job.id))
        self.assertEqual(body["status"], "running")
        self.assertEqual(body["phase"], "collecting")
        self.assertIsNone(body["collection_result"])
        self.assertEqual(body["events"][0]["stage"], "collect")
        self.assertEqual(body["events"][0]["message"], "Detran-MG: buscando…")

    def test_missing_job_is_not_found(self):
        response = self.client.get("/api/v1/collections/00000000-0000-4000-8000-000000000000/")
        self.assertEqual(response.status_code, 404)

    def test_adds_titles_to_saved_summary_events_in_incremental_poll(self):
        from django.utils import timezone

        from articles.models import Article
        from collection.progress import record_event

        url = "https://example.org/noticia"
        article = Article.objects.create(
            title="Calendário de trânsito divulgado",
            url=url,
            canonical_url=url,
            source_name="Veículo",
            first_discovered_at=timezone.now(),
        )
        job = CollectionJob.objects.create()
        start = record_event(
            job, "summarize", f"verificando resumo de {url}", {"article_id": str(article.pk)}
        )
        record_event(job, "summarize", f"Enviando para resumo: {url}.", {"step": "inference"})
        record_event(job, "summarize", f"{url}: completed", {"status": "completed", "url": url})

        response = self.client.get(f"/api/v1/collections/{job.pk}/", {"after_event": start.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["events"]), 2)
        for event in response.json()["events"]:
            self.assertEqual(event["detail"]["title"], article.title)


class CollectionScheduleApiTests(TestCase):
    def setUp(self):
        self.client, _, _ = authenticated_client()

    def test_returns_unscheduled_when_empty(self):
        response = self.client.get("/api/v1/collection-schedule/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"run_times": [], "timezone": "America/Sao_Paulo"},
        )
        self.assertEqual(CollectionSchedule.objects.count(), 1)

    def test_sets_and_reads_run_times(self):
        response = self.client.patch(
            "/api/v1/collection-schedule/",
            {"run_times": ["18:00", "07:30", "12:00"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"run_times": ["07:30", "12:00", "18:00"], "timezone": "America/Sao_Paulo"},
        )
        schedule = CollectionSchedule.objects.get()
        self.assertEqual(schedule.run_times, ["07:30", "12:00", "18:00"])
        listed = self.client.get("/api/v1/collection-schedule/")
        self.assertEqual(listed.json()["run_times"], schedule.run_times)

    def test_clears_run_times(self):
        CollectionSchedule.objects.create(run_times=["07:30"])
        response = self.client.patch(
            "/api/v1/collection-schedule/",
            {"run_times": []},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["run_times"], [])
        self.assertEqual(CollectionSchedule.objects.get().run_times, [])

    def test_rejects_a_patch_without_run_times(self):
        response = self.client.patch(
            "/api/v1/collection-schedule/",
            {},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_rejects_invalid_times_without_saving(self):
        schedule = CollectionSchedule.objects.create(run_times=["07:30"])
        for times in (
            ["07:00", "08:00", "09:00", "10:00"],
            ["08:00", "08:00"],
            ["24:00"],
            None,
        ):
            with self.subTest(times=times):
                response = self.client.patch(
                    "/api/v1/collection-schedule/", {"run_times": times}, format="json"
                )
                self.assertEqual(response.status_code, 400)
                schedule.refresh_from_db()
                self.assertEqual(schedule.run_times, ["07:30"])
