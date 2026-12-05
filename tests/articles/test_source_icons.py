from base64 import b64encode
from email.message import Message
from io import BytesIO, StringIO
from unittest.mock import Mock, patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from PIL import Image

from articles.icon_cache import refresh_source_icons, register_sources
from articles.models import SourceIcon
from articles.source_icons import ICON_LIMIT, IconRedirects, fetch_source_icon, source_origin
from articles.tasks import refresh_icons
from summarization.public_http import BlockedDestination
from tests.api import authenticated_client
from tests.summarization.fixtures import article

ORIGIN = "https://example.org"


def png_bytes():
    output = BytesIO()
    Image.new("RGB", (128, 128), "blue").save(output, format="PNG")
    return output.getvalue()


def response(body, url=ORIGIN, content_type="text/html"):
    stream = BytesIO(body)
    stream.headers = Message()
    stream.headers["Content-Type"] = content_type
    stream.geturl = lambda: url
    return stream


class IconDiscoveryTests(SimpleTestCase):
    @patch("articles.source_icons.public_opener")
    def test_prefers_a_declared_same_domain_icon_and_resizes_it(self, opener):
        page = response(
            b'<link rel="icon" href="/small.png" sizes="16x16">'
            b'<link rel="icon" href="/large.png" sizes="128x128">'
            b'<link rel="icon" href="https://other.example/out.png" sizes="256x256">'
        )
        open_url = opener.return_value.open
        open_url.side_effect = [page, response(png_bytes())]

        png = fetch_source_icon(ORIGIN)

        self.assertEqual(open_url.call_args.args[0], f"{ORIGIN}/large.png")
        with Image.open(BytesIO(png)) as image:
            self.assertEqual(image.size, (64, 64))
            self.assertEqual(image.format, "PNG")

    @patch("articles.source_icons.public_opener")
    def test_invalid_declared_icon_tries_only_the_conventional_favicon(self, opener):
        open_url = opener.return_value.open
        open_url.side_effect = [
            response(b'<link rel="icon" href="/invalid.png">'),
            response(b"<svg/>"),
            response(png_bytes()),
        ]
        self.assertIsNotNone(fetch_source_icon(ORIGIN))
        self.assertEqual(open_url.call_count, 3)
        self.assertEqual(open_url.call_args.args[0], f"{ORIGIN}/favicon.ico")

    @patch("articles.source_icons.public_opener")
    def test_rejects_an_icon_above_the_download_limit(self, opener):
        open_url = opener.return_value.open
        open_url.side_effect = [response(b""), response(b"x" * (ICON_LIMIT + 1))]
        self.assertIsNone(fetch_source_icon(ORIGIN))

    def test_blocks_cross_domain_redirect_before_following_it(self):
        with self.assertRaises(BlockedDestination):
            IconRedirects(ORIGIN).redirect_request(
                Mock(), Mock(), 302, "", {}, "https://other.example/icon.png"
            )

    def test_rejects_unsupported_origin_url_shapes(self):
        unsupported = [
            "file:///tmp/icon.png",
            "https://user:pass@example.org/",
            "https://example.org:8443/",
            "https://example.org:invalid/",
            "https://bad_host.example/",
        ]
        for url in unsupported:
            with self.subTest(url=url):
                self.assertIsNone(source_origin(url))
        self.assertEqual(source_origin("https://EXAMPLE.ORG.:443/news"), ("example.org", ORIGIN))

    @patch("articles.source_icons.public_opener")
    def test_skips_unsupported_declarations_and_can_use_a_valid_favicon(self, opener):
        page = response(
            b'<link rel="stylesheet" href="/style.css">'
            b'<link rel="icon">'
            b'<link rel="icon" href="http://example.org/plain.png">'
            b'<link rel="icon" href="/icon.svg" type="image/svg+xml">'
            b'<link rel="icon" href="/favicon.ico" sizes="any">'
        )
        open_url = opener.return_value.open
        open_url.side_effect = [page, response(png_bytes())]

        self.assertIsNotNone(fetch_source_icon(ORIGIN))
        self.assertEqual(open_url.call_count, 2)
        self.assertEqual(open_url.call_args.args[0], f"{ORIGIN}/favicon.ico")


class IconCacheTests(TestCase):
    @patch("articles.icon_cache.fetch_source_icon")
    def test_backfills_saved_article_domains_without_downloading_icons(self, fetch):
        article(url=f"{ORIGIN}/one")
        article(url=f"{ORIGIN}/two")
        article(url="https://other.example/one")
        output = StringIO()

        call_command("register_source_icons", stdout=output)
        call_command("register_source_icons", stdout=output)

        self.assertEqual(
            set(SourceIcon.objects.values_list("hostname", flat=True)),
            {"example.org", "other.example"},
        )
        self.assertEqual(output.getvalue().splitlines(), ["Source domains registered."] * 2)
        fetch.assert_not_called()

    @patch("articles.icon_cache.fetch_source_icon", return_value=None)
    def test_failed_discovery_is_retried_later_instead_of_on_every_tick(self, fetch):
        register_sources([f"{ORIGIN}/one"])
        before = SourceIcon.objects.get().next_fetch_at

        self.assertEqual(refresh_icons(), 0)
        self.assertEqual(refresh_icons(), 0)

        cached = SourceIcon.objects.get()
        self.assertIsNone(cached.png)
        self.assertGreater(cached.next_fetch_at, before)
        fetch.assert_called_once_with(ORIGIN)

    @patch("articles.icon_cache.fetch_source_icon", return_value=b"png")
    def test_fetches_once_per_domain_until_refresh_is_due(self, fetch):
        register_sources([f"{ORIGIN}/one", f"{ORIGIN}/two"])
        self.assertEqual(refresh_source_icons(), 1)
        self.assertEqual(refresh_source_icons(), 0)
        self.assertEqual(SourceIcon.objects.get().png, b"png")
        fetch.assert_called_once_with(ORIGIN)

    @patch("articles.icon_cache.fetch_source_icon")
    def test_article_list_returns_only_cached_icons_and_keeps_missing_sources(self, fetch):
        cached = article(url=f"{ORIGIN}/one", canonical_url=f"{ORIGIN}/one")
        missing = article(
            url="https://other.example/one", canonical_url="https://other.example/one"
        )
        register_sources([cached.url, missing.url])
        png = png_bytes()
        SourceIcon.objects.filter(pk="example.org").update(png=png)
        client, _, _ = authenticated_client()

        response = client.get("/api/v1/articles/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)
        icons = {}
        for result in response.json()["results"]:
            icons[result["id"]] = result["source_icon"]
        expected = "data:image/png;base64," + b64encode(png).decode("ascii")
        self.assertEqual(icons[str(cached.pk)], expected)
        self.assertIsNone(icons[str(missing.pk)])
        fetch.assert_not_called()
