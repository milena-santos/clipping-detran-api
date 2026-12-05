from django.test import SimpleTestCase

from articles.canonical import (
    CanonicalUrlError,
    normalize_url,
    registrable_domain,
    same_registrable,
)


class CanonicalUrlTests(SimpleTestCase):
    def test_drops_tracking_fragment_and_default_port(self):
        url = "https://Example.com:443/Path/?utm_source=x&gclid=1&id=2#frag"
        self.assertEqual(normalize_url(url), "https://example.com/Path?id=2")

    def test_keeps_the_root_slash_and_www(self):
        self.assertEqual(normalize_url("https://www.Example.com/"), "https://www.example.com/")
        self.assertEqual(normalize_url("https://example.com/a/"), "https://example.com/a")

    def test_keeps_a_non_default_port(self):
        self.assertEqual(normalize_url("https://example.com:8443/a"), "https://example.com:8443/a")

    def test_rejects_a_url_without_a_host(self):
        with self.assertRaises(CanonicalUrlError):
            normalize_url("not-a-url")

    def test_rejects_a_url_without_http(self):
        with self.assertRaises(CanonicalUrlError):
            normalize_url("ftp://example.com/a")

    def test_registrable_domain_keeps_one_label_above_the_public_suffix(self):
        self.assertEqual(registrable_domain("www.jornaldasgerais.com.br"), "jornaldasgerais.com.br")
        self.assertEqual(registrable_domain("www.detran.mg.gov.br"), "detran.mg.gov.br")
        self.assertEqual(registrable_domain("www.city.kawasaki.jp"), "city.kawasaki.jp")
        self.assertNotEqual(
            registrable_domain("detran.mg.gov.br"),
            registrable_domain("agenciaminas.mg.gov.br"),
        )
        self.assertTrue(
            same_registrable("https://www.example.com/amp", "https://example.com/noticia")
        )
        self.assertFalse(same_registrable("https://example.com/a", "https://example.org/a"))

    def test_uses_the_publisher_url_from_a_google_redirect(self):
        url = "https://www.google.com/url?q=https://example.com/a/"
        self.assertEqual(normalize_url(url), "https://example.com/a")
