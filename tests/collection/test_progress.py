from datetime import datetime, timezone

from django.test import TestCase

from collection.models import CollectionJob, CollectionJobEvent
from collection.progress import finish_job, record_event


class CollectionProgressTests(TestCase):
    def test_records_collect_and_summarize_events(self):
        job = CollectionJob.objects.create()
        now = datetime(2026, 12, 4, 16, 0, tzinfo=timezone.utc)
        collect = record_event(
            job,
            CollectionJobEvent.Stage.COLLECT,
            "Detran-MG: buscando…",
            detail={"query_term": "Detran-MG"},
            at=now,
        )
        summarize = record_event(
            job,
            CollectionJobEvent.Stage.SUMMARIZE,
            "resumindo https://example.com/noticia",
            detail={"article_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7"},
            at=now,
        )
        self.assertEqual(job.events.count(), 2)
        self.assertEqual(collect.stage, CollectionJobEvent.Stage.COLLECT)
        self.assertEqual(summarize.stage, CollectionJobEvent.Stage.SUMMARIZE)
        self.assertEqual(collect.detail["query_term"], "Detran-MG")

    def test_finishes_a_running_job_as_succeeded(self):
        now = datetime(2026, 12, 4, 16, 0, tzinfo=timezone.utc)
        job = CollectionJob.objects.create(
            status=CollectionJob.Status.RUNNING,
            phase=CollectionJob.Phase.SUMMARIZING,
            started_at=now,
        )
        finish_job(job, CollectionJob.Status.SUCCEEDED, now=now)
        job.refresh_from_db()
        self.assertEqual(job.status, CollectionJob.Status.SUCCEEDED)
        self.assertEqual(job.phase, CollectionJob.Phase.DONE)
        self.assertEqual(job.started_at, now)
        self.assertEqual(job.finished_at, now)

    def test_marks_failed_with_error(self):
        job = CollectionJob.objects.create(
            status=CollectionJob.Status.RUNNING, phase=CollectionJob.Phase.COLLECTING
        )
        finish_job(job, CollectionJob.Status.FAILED, "SerpApi timeout")
        job.refresh_from_db()
        self.assertEqual(job.status, CollectionJob.Status.FAILED)
        self.assertEqual(job.phase, CollectionJob.Phase.DONE)
        self.assertEqual(job.error, "SerpApi timeout")
        self.assertIsNotNone(job.finished_at)
