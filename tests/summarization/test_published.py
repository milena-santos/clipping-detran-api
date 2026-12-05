from datetime import datetime, timezone
from unittest.mock import patch
from urllib.error import URLError

from django.test import TestCase

from summarization.extract import extract_pending
from tests.summarization.fixtures import (
    DEFAULT_DISCOVERED_AT,
    DEFAULT_EXECUTED_AT,
    article,
    article_html,
    http_response,
    search_result,
)

PUBLISHED_AT = datetime(2026, 12, 1, 13, 15, tzinfo=timezone.utc)


class PublishedAtTests(TestCase):
    def test_uses_the_article_date_published(self):
        head = """
        <meta property="article:published_time" content="2026-11-01T10:00:00Z">
        <time datetime="2026-10-01T10:00:00Z"></time>
        <script type="application/ld+json">
        {"@type": "NewsArticle", "dateModified": "2026-12-02T00:00:00Z", "datePublished": "2026-12-01T10:15:00-03:00"}
        </script>
        """
        created = article()
        with patch(
            "summarization.read.urlopen",
            return_value=http_response(article_html(head=head)),
        ):
            extract_pending(DEFAULT_EXECUTED_AT)
        created.refresh_from_db()
        self.assertEqual(created.published_at, PUBLISHED_AT)
        self.assertEqual(created.first_discovered_at, DEFAULT_DISCOVERED_AT)

    def test_uses_the_article_inside_a_graph(self):
        head = """
        <script type="application/ld+json">
        {"@graph": [
            {"@type": "WebPage", "datePublished": "2026-10-01T00:00:00Z"},
            {"@type": ["BlogPosting", "WebPage"], "datePublished": "2026-12-01T13:15:00Z"}
        ]}
        </script>
        """
        created = article()
        with patch(
            "summarization.read.urlopen",
            return_value=http_response(article_html(head=head)),
        ):
            extract_pending(DEFAULT_EXECUTED_AT)
        created.refresh_from_db()
        self.assertEqual(created.published_at, PUBLISHED_AT)

    def test_leaves_the_date_empty_when_the_first_article_has_no_timezone(self):
        head = """
        <script type="application/ld+json">
        {"@graph": [
            {"@type": "Article", "datePublished": "2026-12-01"},
            {"@type": "NewsArticle", "datePublished": "2026-12-01T13:15:00Z"}
        ]}
        </script>
        """
        created = article()
        with patch(
            "summarization.read.urlopen",
            return_value=http_response(article_html(head=head)),
        ):
            extract_pending(DEFAULT_EXECUTED_AT)
        created.refresh_from_db()
        self.assertIsNone(created.published_at)

    def test_leaves_the_date_empty_without_an_article_node(self):
        head = """
        <meta property="article:published_time" content="2026-12-01T13:15:00Z">
        <time datetime="2026-12-01T13:15:00Z"></time>
        <script type="application/ld+json">{"@type": "WebPage", "datePublished": "2026-12-01T13:15:00Z"}</script>
        """
        created = article()
        search_result(created, raw_item={"date": "há 3 horas"})
        with patch(
            "summarization.read.urlopen",
            return_value=http_response(article_html(head=head)),
        ):
            extract_pending(DEFAULT_EXECUTED_AT)
        created.refresh_from_db()
        self.assertIsNone(created.published_at)
        self.assertEqual(created.first_discovered_at, DEFAULT_DISCOVERED_AT)

    def test_clears_a_stored_date_when_the_page_has_none(self):
        created = article()
        created.published_at = PUBLISHED_AT
        created.save(update_fields=["published_at"])
        with patch(
            "summarization.read.urlopen",
            return_value=http_response(article_html()),
        ):
            extract_pending(DEFAULT_EXECUTED_AT)
        created.refresh_from_db()
        self.assertIsNone(created.published_at)

    def test_keeps_the_stored_date_while_the_page_is_pending(self):
        created = article()
        created.published_at = PUBLISHED_AT
        created.save(update_fields=["published_at"])
        with patch("summarization.read.urlopen", side_effect=URLError("timed out")):
            extract_pending(DEFAULT_EXECUTED_AT)
        created.refresh_from_db()
        self.assertEqual(created.published_at, PUBLISHED_AT)
