import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from unittest.mock import patch
from urllib.error import URLError

from django.db import connections
from django.test import TestCase, TransactionTestCase

from articles.models import Article
from collection.models import SearchResult
from summarization.extract import extract_pending, store
from summarization.models import ArticleSummary, ArticleText
from summarization.read import extracted
from summarization.summarize import summarize_one
from tests.summarization.fixtures import (
    article,
    article_html,
    http_response,
    search_result,
    search_run,
)

EARLIER = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
CANONICAL = "https://example.com/noticia"
ALIAS = "https://example.com/amp"
BODY = "The publisher announced the updated licensing schedule. " * 5


class CanonicalMergeTests(TestCase):
    def test_replaces_the_canonical_url_and_keeps_the_discovery(self):
        created = article("https://example.com/amp", EARLIER)
        page = article_html(canonical="https://example.com/noticia/")
        with patch("summarization.read.urlopen", return_value=http_response(page)):
            extract_pending(NOW)
        created.refresh_from_db()
        self.assertEqual(created.canonical_url, "https://example.com/noticia")
        self.assertEqual(created.url, "https://example.com/amp")
        self.assertEqual(created.first_discovered_at, EARLIER)

    def test_resolves_a_relative_canonical_on_the_same_registrable(self):
        created = article("https://www.example.com/amp", EARLIER)
        with patch(
            "summarization.read.urlopen",
            return_value=http_response(article_html(canonical="/noticia")),
        ):
            extract_pending(NOW)
        created.refresh_from_db()
        self.assertEqual(created.canonical_url, "https://www.example.com/noticia")

    def test_ignores_a_canonical_on_another_registrable(self):
        created = article("https://example.com/amp", EARLIER)
        with patch(
            "summarization.read.urlopen",
            return_value=http_response(article_html(canonical="https://example.org/noticia")),
        ):
            extract_pending(NOW)
        created.refresh_from_db()
        self.assertEqual(created.canonical_url, "https://example.com/amp")

    def test_merges_into_the_existing_article_and_keeps_the_earlier_discovery(self):
        keeper = article("https://example.com/noticia", LATER, title="Título já gravado")
        duplicate = article("https://example.com/amp", EARLIER, title="Título da amp")
        search = search_run()
        search_result(keeper, search)
        moved = search_result(duplicate, search)
        pages = {
            "https://example.com/noticia": article_html(canonical="https://example.com/noticia"),
            "https://example.com/amp": article_html(canonical="https://example.com/noticia"),
        }
        with patch(
            "summarization.read.urlopen",
            side_effect=lambda request, timeout: http_response(pages[request.full_url]),
        ):
            extract_pending(NOW)
        keeper.refresh_from_db()
        self.assertFalse(Article.objects.filter(pk=duplicate.pk).exists())
        self.assertEqual(keeper.title, "Título já gravado")
        self.assertEqual(keeper.first_discovered_at, EARLIER)
        self.assertEqual(keeper.url, "https://example.com/noticia")
        self.assertEqual(SearchResult.objects.filter(article=keeper).count(), 1)
        self.assertFalse(SearchResult.objects.filter(pk=moved.pk).exists())
        self.assertEqual(
            ArticleText.objects.get(article=keeper).body, "O CRLV passa a valer em novembro."
        )

    def test_moves_the_result_when_the_runs_differ(self):
        keeper = article("https://example.com/noticia", LATER)
        duplicate = article("https://example.com/amp", EARLIER)
        moved = search_result(duplicate, search_run())
        pages = {
            "https://example.com/noticia": article_html(),
            "https://example.com/amp": article_html(canonical="https://example.com/noticia"),
        }
        with patch(
            "summarization.read.urlopen",
            side_effect=lambda request, timeout: http_response(pages[request.full_url]),
        ):
            extract_pending(NOW)
        moved.refresh_from_db()
        self.assertEqual(moved.article_id, keeper.id)

    def test_does_not_merge_while_the_page_is_pending(self):
        created = article("https://example.com/amp", EARLIER)
        with patch("summarization.read.urlopen", side_effect=URLError("timed out")):
            extract_pending(NOW)
        created.refresh_from_db()
        self.assertEqual(created.canonical_url, "https://example.com/amp")

    def test_preserves_the_duplicate_data_when_the_keeper_has_no_usable_data(self):
        keeper = article(CANONICAL, LATER)
        duplicate = article(ALIAS, EARLIER)
        duplicate.published_at = EARLIER
        duplicate.save(update_fields=["published_at"])
        ArticleText.objects.create(article=keeper, status=ArticleText.Status.UNAVAILABLE)
        ArticleSummary.objects.create(article=keeper, status=ArticleSummary.Status.UNAVAILABLE)
        summary = ArticleSummary.objects.create(
            article=duplicate,
            status=ArticleSummary.Status.COMPLETED,
            summary="Published summary.",
            model_name="previous-model",
        )
        search = search_run()
        kept_result = search_result(keeper, search)
        kept_result.position = 8
        kept_result.save(update_fields=["position"])
        search_result(duplicate, search)
        other_run = search_result(duplicate, search_run())

        text = store(duplicate, extracted(BODY, None, CANONICAL), NOW)

        keeper.refresh_from_db()
        summary.refresh_from_db()
        kept_result.refresh_from_db()
        other_run.refresh_from_db()
        self.assertFalse(Article.objects.filter(pk=duplicate.pk).exists())
        self.assertEqual(keeper.first_discovered_at, EARLIER)
        self.assertEqual(keeper.published_at, EARLIER)
        self.assertEqual(text.article_id, keeper.pk)
        self.assertEqual(text.body, BODY)
        self.assertEqual(summary.article_id, keeper.pk)
        self.assertEqual(summary.summary, "Published summary.")
        self.assertEqual(summary.model_name, "previous-model")
        self.assertEqual(kept_result.position, 1)
        self.assertEqual(kept_result.raw_item["link"], ALIAS)
        self.assertEqual(other_run.article_id, keeper.pk)
        self.assertEqual(SearchResult.objects.filter(article=keeper).count(), 2)

    def test_prefers_the_canonical_data_when_both_articles_have_valid_content(self):
        keeper = article(CANONICAL, LATER)
        duplicate = article(ALIAS, EARLIER)
        keeper.published_at = LATER
        keeper.save(update_fields=["published_at"])
        canonical_body = "Canonical text. " * 20
        ArticleText.objects.create(
            article=keeper, status=ArticleText.Status.EXTRACTED, body=canonical_body
        )
        ArticleSummary.objects.create(
            article=keeper, status=ArticleSummary.Status.COMPLETED, summary="Canonical summary."
        )
        ArticleSummary.objects.create(
            article=duplicate, status=ArticleSummary.Status.COMPLETED, summary="Duplicate summary."
        )

        text = store(duplicate, extracted(BODY, EARLIER, CANONICAL), NOW)
        keeper.refresh_from_db()
        self.assertEqual(text.body, canonical_body)
        self.assertEqual(keeper.published_at, LATER)
        self.assertEqual(ArticleSummary.objects.get(article=keeper).summary, "Canonical summary.")
        self.assertEqual(ArticleSummary.objects.count(), 1)
        self.assertIsNone(store(duplicate, extracted(BODY, NOW, CANONICAL), NOW))

    def test_prefers_text_long_enough_to_summarize(self):
        keeper = article(CANONICAL, LATER)
        duplicate = article(ALIAS, EARLIER)
        ArticleText.objects.create(
            article=keeper, status=ArticleText.Status.EXTRACTED, body="Short text."
        )
        text = store(duplicate, extracted(BODY, None, CANONICAL), NOW)
        self.assertEqual(text.article_id, keeper.pk)
        self.assertEqual(text.body, BODY)

    def test_exhausted_duplicate_reservation_does_not_displace_pending_summary(self):
        keeper = article(CANONICAL, LATER)
        duplicate = article(ALIAS, EARLIER)
        pending = ArticleSummary.objects.create(
            article=keeper, status=ArticleSummary.Status.PENDING
        )
        ArticleSummary.objects.create(
            article=duplicate,
            status=ArticleSummary.Status.PROCESSING,
            started_at=EARLIER,
            attempt_count=ArticleSummary.MAX_ATTEMPTS,
        )
        with patch("articles.catalog.timezone.now", return_value=NOW):
            store(duplicate, extracted(BODY, None, CANONICAL), NOW)
        self.assertEqual(ArticleSummary.objects.get(article=keeper).pk, pending.pk)

    @patch("summarization.summarize.complete")
    def test_moves_an_inflight_summary_and_accepts_its_result_on_the_keeper(self, complete):
        keeper = article(CANONICAL, LATER)
        duplicate = article(ALIAS, EARLIER)
        ArticleText.objects.create(
            article=duplicate, status=ArticleText.Status.EXTRACTED, body=BODY
        )
        ArticleSummary.objects.create(article=keeper, status=ArticleSummary.Status.PENDING)

        def answer(*args):
            store(duplicate, extracted(BODY, None, CANONICAL), NOW)
            return json.dumps({"summary": "New summary."})

        complete.side_effect = answer
        summary = summarize_one(duplicate.pk, NOW)

        self.assertEqual(summary.article_id, keeper.pk)
        self.assertEqual(summary.status, ArticleSummary.Status.COMPLETED)
        self.assertEqual(summary.summary, "New summary.")

    @patch("summarization.summarize.complete")
    def test_ignores_an_inflight_summary_if_the_keeper_already_has_a_valid_one(self, complete):
        keeper = article(CANONICAL, LATER)
        duplicate = article(ALIAS, EARLIER)
        ArticleText.objects.create(
            article=duplicate, status=ArticleText.Status.EXTRACTED, body=BODY
        )
        ArticleSummary.objects.create(
            article=keeper, status=ArticleSummary.Status.COMPLETED, summary="Canonical summary."
        )

        def answer(*args):
            store(duplicate, extracted(BODY, None, CANONICAL), NOW)
            return json.dumps({"summary": "Late duplicate summary."})

        complete.side_effect = answer
        self.assertIsNone(summarize_one(duplicate.pk, NOW))
        self.assertEqual(ArticleSummary.objects.get(article=keeper).summary, "Canonical summary.")

    @patch("articles.catalog.move_preferred_record", side_effect=RuntimeError("Merge interrupted."))
    def test_rolls_back_publication_and_links_when_merge_fails(self, move_preferred_record):
        keeper = article(CANONICAL, LATER)
        duplicate = article(ALIAS, EARLIER)
        linked = search_result(duplicate, search_run())
        with self.assertRaisesMessage(RuntimeError, "Merge interrupted."):
            store(duplicate, extracted(BODY, EARLIER, CANONICAL), NOW)
        keeper.refresh_from_db()
        linked.refresh_from_db()
        self.assertEqual(keeper.first_discovered_at, LATER)
        self.assertIsNone(keeper.published_at)
        self.assertEqual(linked.article_id, duplicate.pk)
        self.assertFalse(ArticleText.objects.filter(article=duplicate).exists())


class ConcurrentCanonicalMergeTests(TransactionTestCase):
    def test_two_articles_adopting_the_same_new_canonical_keep_both_links(self):
        first = article(ALIAS, EARLIER)
        second = article("https://example.com/print", LATER)
        search_result(first, search_run())
        search_result(second, search_run())
        ready = Barrier(2)

        def persist(created):
            try:
                ready.wait(timeout=5)
                store(created, extracted(BODY, None, CANONICAL), NOW)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first_read = executor.submit(persist, first)
            second_read = executor.submit(persist, second)
            first_read.result(timeout=10)
            second_read.result(timeout=10)
        kept = Article.objects.get(canonical_url=CANONICAL)
        self.assertEqual(Article.objects.count(), 1)
        self.assertEqual(kept.first_discovered_at, EARLIER)
        self.assertEqual(SearchResult.objects.filter(article=kept).count(), 2)
