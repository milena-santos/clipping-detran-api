from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

from django.test import TestCase

from articles.models import Article
from collection.collect import collect_active
from collection.models import SearchQuery, SearchResult, SearchRun
from providers import SearchError
from tests.collection.fixtures import search_query


def query(**overrides):
    values = {
        "term": "Detran-MG",
        "provider": "serpapi",
        "lookback_days": 7,
        "active": True,
    }
    values.update(overrides)
    return search_query(**values)


ITEM = {
    "title": "Detran-MG divulga orientações",
    "link": "https://Example.com/a/?utm_source=news",
    "source": "Example",
}


def found(raw):
    return {
        "title": raw.get("title"),
        "source": raw.get("source"),
        "link": raw["link"],
        "raw": raw,
    }


class CollectTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 3, 1, 30, tzinfo=timezone.utc)
        self.fetch = MagicMock()
        patcher = patch.dict("collection.collect.PROVIDERS", {"serpapi": self.fetch})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_stores_the_run_the_article_and_the_raw_item(self):
        self.fetch.return_value = {
            "parameters": [{"q": "Detran-MG", "gl": "br", "hl": "pt-br"}],
            "pages": [{"organic_results": [ITEM]}],
            "items": [found(ITEM)],
            "result_count": 1,
        }
        query()
        runs = collect_active(self.now)
        self.fetch.assert_called_once_with("Detran-MG", date(2026, 11, 25), date(2026, 12, 2))
        run = runs[0]
        self.assertEqual(run.status, SearchRun.Status.SUCCEEDED)
        self.assertEqual(run.result_count, 1)
        self.assertEqual(run.request_parameters[0]["gl"], "br")
        self.assertEqual(run.raw_response["pages"][0]["organic_results"][0]["link"], ITEM["link"])
        self.assertEqual(run.window_start.isoformat(), "2026-11-25T00:00:00-03:00")
        article = Article.objects.get()
        self.assertEqual(article.canonical_url, "https://example.com/a")
        self.assertEqual(article.url, ITEM["link"])
        self.assertIsNone(article.published_at)
        self.assertEqual(article.first_discovered_at, self.now)
        result = SearchResult.objects.get()
        self.assertEqual(result.search_run_id, run.id)
        self.assertEqual(result.article_id, article.id)
        self.assertEqual(result.position, 1)
        self.assertEqual(result.raw_item["source"], "Example")

    def test_second_run_does_not_move_the_first_discovery(self):
        self.fetch.return_value = {
            "parameters": [],
            "pages": [],
            "items": [found(ITEM)],
            "result_count": 1,
        }
        query()
        collect_active(self.now)
        later = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
        collect_active(later)
        article = Article.objects.get()
        self.assertEqual(article.first_discovered_at, self.now)
        self.assertEqual(SearchRun.objects.count(), 2)
        self.assertEqual(SearchResult.objects.count(), 2)

    def test_skips_an_item_without_title_or_source(self):
        self.fetch.return_value = {
            "parameters": [],
            "pages": [],
            "result_count": 3,
            "items": [
                found({"link": "https://example.com/no-title", "source": "Example"}),
                found({"link": "https://example.com/blank", "title": "  ", "source": "Example"}),
                found({"link": "https://example.com/no-source", "title": "Titulo"}),
            ],
        }
        query()
        run = collect_active(self.now)[0]
        self.assertEqual(run.status, SearchRun.Status.SUCCEEDED)
        self.assertEqual(Article.objects.count(), 0)
        self.assertEqual(SearchResult.objects.count(), 0)

    def test_skips_an_inactive_query(self):
        query(active=False)
        collect_active(self.now)
        self.fetch.assert_not_called()
        self.assertEqual(SearchRun.objects.count(), 0)

    def test_failed_search_does_not_create_an_article(self):
        error = SearchError("down")
        error.parameters = [{"q": "Detran-MG"}]
        error.pages = []
        self.fetch.side_effect = error
        query()
        run = collect_active(self.now)[0]
        self.assertEqual(run.status, SearchRun.Status.FAILED)
        self.assertEqual(run.error, "down")
        self.assertEqual(Article.objects.count(), 0)

    def test_unknown_provider_fails_the_run(self):
        query(provider="other")
        run = collect_active(self.now)[0]
        self.fetch.assert_not_called()
        self.assertEqual(run.status, SearchRun.Status.FAILED)
        self.assertEqual(run.error, "Unsupported provider.")
        self.assertEqual(Article.objects.count(), 0)
