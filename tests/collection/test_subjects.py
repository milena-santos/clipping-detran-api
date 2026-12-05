from unittest.mock import Mock, patch

from django.test import TestCase

from collection.models import CollectionJob, SearchRun, SearchSubject
from collection.tasks import run_collection_job
from llm.errors import CompletionError
from tests.api import authenticated_client
from tests.collection.fixtures import search_query


class SearchSubjectTests(TestCase):
    def setUp(self):
        self.client, _, _ = authenticated_client()

    @patch(
        "collection.suggestions.complete",
        return_value='{"terms": [" banana ", "BANANA", "bananas"]}',
    )
    def test_suggestions_remain_unsaved_until_confirmation(self, complete):
        url = "/api/v1/search-subjects/"
        suggestion = self.client.post(f"{url}suggestions/", {"name": "Banana"}, format="json")
        self.assertEqual(suggestion.status_code, 200)
        self.assertEqual(suggestion.json()["terms"], ["banana", "bananas"])
        self.assertFalse(SearchSubject.objects.filter(name="Banana").exists())

        confirmed = self.client.post(url, {"name": "Banana", "terms": ["bananas"]}, format="json")
        self.assertEqual(confirmed.status_code, 201)
        self.assertEqual(confirmed.json()["queries"][0]["term"], "bananas")
        self.assertEqual(len(confirmed.json()["queries"]), 1)
        complete.assert_called_once()

    @patch("collection.suggestions.complete", side_effect=CompletionError("Provider offline."))
    def test_suggestions_failure_does_not_prevent_manual_confirmation(self, complete):
        url = "/api/v1/search-subjects/"
        response = self.client.post(f"{url}suggestions/", {"name": "Bananinha"}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["detail"], "Search suggestions are temporarily unavailable."
        )
        manual = self.client.post(url, {"name": "Bananinha", "terms": ["bananinha"]}, format="json")
        self.assertEqual(manual.status_code, 201)

    def test_rejects_duplicate_terms_without_creating_a_partial_subject(self):
        response = self.client.post(
            "/api/v1/search-subjects/",
            {"name": "Banana", "terms": ["banana", "BANANA"]},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["terms"], ["Search terms must be distinct."])
        self.assertFalse(SearchSubject.objects.filter(name="Banana").exists())


class ScopedCollectionTests(TestCase):
    def setUp(self):
        self.client, _, _ = authenticated_client()
        self.banana = SearchSubject.objects.create(name="Banana")
        self.detran = SearchSubject.objects.create(name="Detran")
        self.other = SearchSubject.objects.create(name="Outro")

    @patch("collection.tasks.run_collection_job.apply_async", return_value=Mock(id="published"))
    def test_reuses_only_the_same_selection(self, publish):
        url = "/api/v1/collections/"
        banana = str(self.banana.pk)
        detran = str(self.detran.pk)
        with self.captureOnCommitCallbacks(execute=True):
            first = self.client.post(url, {"subject_ids": [banana, detran]}, format="json")
            repeated = self.client.post(url, {"subject_ids": [detran, banana]}, format="json")
            different = self.client.post(url, {"subject_ids": [banana]}, format="json")
        self.assertEqual(first.status_code, 202)
        self.assertEqual(first.json()["id"], repeated.json()["id"])
        self.assertNotEqual(first.json()["id"], different.json()["id"])
        self.assertEqual(publish.call_count, 2)

    def test_worker_runs_only_active_terms_in_selected_subjects_and_records_steps(self):
        banana = search_query("banana", self.banana)
        detran = search_query("detran", self.detran)
        search_query("bananas", self.banana, active=False)
        search_query("outro", self.other)
        job = CollectionJob.objects.create(subject_ids=[str(self.banana.pk), str(self.detran.pk)])
        fetch = Mock(return_value={"items": [], "pages": [], "parameters": [], "result_count": 0})
        with patch.dict("collection.collect.PROVIDERS", {"serpapi": fetch}):
            run_collection_job(str(job.pk))
        self.assertEqual(
            set(SearchRun.objects.values_list("query_id", flat=True)), {banana.pk, detran.pk}
        )
        self.assertEqual(fetch.call_count, 2)
        response = self.client.get(f"/api/v1/collections/{job.pk}/")
        self.assertEqual(response.json()["phase"], "done")
        steps = []
        for event in response.json()["events"]:
            steps.append(event["detail"].get("step"))
        self.assertEqual(steps[0], "start")
        self.assertIn("validate", steps)
        self.assertIn("summarize", steps)
        self.assertEqual(steps[-1], "done")

        events = response.json()["events"]
        incremental = self.client.get(
            f"/api/v1/collections/{job.pk}/", {"after_event": events[-2]["id"]}
        )
        self.assertEqual(incremental.json()["events"], [events[-1]])
