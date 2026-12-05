from datetime import datetime, timezone
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.test import TestCase

from summarization.extract import extract_pending
from summarization.models import ArticleText
from summarization.read import USER_AGENT, read_page
from tests.summarization.fixtures import article, http_response


class ReadPageTests(TestCase):
    def test_sends_a_browser_user_agent(self):
        seen = {}

        def fake(request, timeout):
            seen["user_agent"] = request.get_header("User-agent")
            seen["accept_language"] = request.get_header("Accept-language")
            return http_response(
                "<html><body><p>O CRLV passa a valer em novembro.</p></body></html>"
            )

        with patch("summarization.read.urlopen", side_effect=fake):
            read_page("https://example.com/noticia", "Calendário")
        self.assertEqual(seen["user_agent"], USER_AGENT)
        self.assertIn("Chrome/", seen["user_agent"])
        self.assertEqual(seen["accept_language"], "pt-BR,pt;q=0.9")

    def test_drops_chrome_and_keeps_the_rest_of_the_page(self):
        html = """
        <html><body>
        <header>Topo do site</header>
        <nav>Menu do site</nav>
        <article><h1>Detran-MG divulga o calendário</h1><p>O CRLV passa a valer em novembro.</p></article>
        <article><p>Outra nota da página.</p></article>
        <footer>Rodapé do site</footer>
        </body></html>
        """
        with patch("summarization.read.urlopen", return_value=http_response(html)):
            reading = read_page("https://example.com/noticia", "Detran-MG divulga o calendário")
        self.assertEqual(reading.status, "extracted")
        self.assertIn("O CRLV passa a valer em novembro.", reading.body)
        self.assertIn("Outra nota da página.", reading.body)
        self.assertNotIn("Topo do site", reading.body)
        self.assertNotIn("Menu do site", reading.body)
        self.assertNotIn("Rodapé do site", reading.body)

    def test_keeps_text_after_a_stray_closing_tag(self):
        html = """
        <html><body>
        <header>Topo</header>
        </section>
        <main><p>O CRLV passa a valer em novembro.</p></main>
        </body></html>
        """
        with patch("summarization.read.urlopen", return_value=http_response(html)):
            reading = read_page("https://example.com/noticia", "Calendário")
        self.assertIn("O CRLV passa a valer em novembro.", reading.body)
        self.assertNotIn("Topo", reading.body)

    def test_keeps_text_inside_main(self):
        html = "<html><body><main><p>Texto do portal sobre a taxa da CNH.</p></main></body></html>"
        with patch("summarization.read.urlopen", return_value=http_response(html)):
            reading = read_page("https://example.com/noticia", "Taxa")
        self.assertEqual(reading.body, "Texto do portal sobre a taxa da CNH.")

    def test_uses_the_body_when_the_page_has_no_region(self):
        html = "<html><body><nav>Menu</nav><p>A prefeitura divulgou o canal de atendimento.</p></body></html>"
        with patch("summarization.read.urlopen", return_value=http_response(html)):
            reading = read_page("https://example.com/noticia", "Januária")
        self.assertEqual(reading.body, "A prefeitura divulgou o canal de atendimento.")

    def test_marks_a_title_only_page_unavailable(self):
        html = "<html><head><title>Detran-MG divulga o calendário</title></head><body><article><h1>Detran-MG divulga o calendário</h1></article></body></html>"
        with patch("summarization.read.urlopen", return_value=http_response(html)):
            reading = read_page("https://example.com/noticia", "Detran-MG divulga o calendário")
        self.assertEqual(reading.status, "unavailable")
        self.assertEqual(reading.body, "")

    def test_leaves_a_page_empty_when_only_the_description_remains(self):
        html = """
        <html><head>
        <meta property="og:description" content='10 likes - detranmg: "O DETRAN-MG marcou presença no encontro."'>
        </head><body><h1>Detran-MG divulga o calendário</h1></body></html>
        """
        with patch("summarization.read.urlopen", return_value=http_response(html)):
            reading = read_page("https://example.com/noticia", "Detran-MG divulga o calendário")
        self.assertEqual(reading.status, "unavailable")
        self.assertEqual(reading.body, "")

    def test_marks_a_blocked_page_unavailable(self):
        error = HTTPError("https://example.com/noticia", 403, "Forbidden", hdrs=None, fp=None)
        with patch("summarization.read.urlopen", side_effect=error):
            reading = read_page("https://example.com/noticia", "Detran-MG divulga o calendário")
        self.assertEqual(reading.status, "unavailable")
        self.assertEqual(reading.error, "HTTP 403")

    def test_keeps_a_server_error_pending(self):
        error = HTTPError("https://example.com/noticia", 500, "Error", hdrs=None, fp=None)
        with patch("summarization.read.urlopen", side_effect=error):
            reading = read_page("https://example.com/noticia", "Detran-MG divulga o calendário")
        self.assertEqual(reading.status, "pending")
        self.assertEqual(reading.error, "HTTP 500")

    def test_keeps_a_network_error_pending(self):
        with patch("summarization.read.urlopen", side_effect=URLError("timed out")):
            reading = read_page("https://example.com/noticia", "Detran-MG divulga o calendário")
        self.assertEqual(reading.status, "pending")
        self.assertIn("timed out", reading.error)


class ExtractPendingTests(TestCase):
    def test_stores_the_text_and_does_not_read_it_again(self):
        created = article()
        html = (
            "<html><body><article><p>O CRLV passa a valer em novembro.</p></article></body></html>"
        )
        now = datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)
        with patch("summarization.read.urlopen", return_value=http_response(html)) as fetch:
            stored = extract_pending(now)
            again = extract_pending(now)
        self.assertEqual(stored[0].status, ArticleText.Status.EXTRACTED)
        self.assertEqual(stored[0].extracted_at, now)
        self.assertEqual(again, [])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(created.text.body, "O CRLV passa a valer em novembro.")
