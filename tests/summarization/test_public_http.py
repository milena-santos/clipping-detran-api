import io
import socket
from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from summarization.public_http import PUBLIC_OPENER, PublicHTTPSHandler
from summarization.read import read_page


def address(ip, port=80):
    if ":" in ip:
        return socket.AF_INET6, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port, 0, 0)
    return socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, port)


def response_socket(response):
    connection = Mock()
    connection.makefile.return_value = io.BytesIO(response)
    return connection


class PublicArticleReaderTests(SimpleTestCase):
    @patch("summarization.public_http.socket.socket")
    @patch("summarization.public_http.socket.getaddrinfo")
    def test_rejects_invalid_urls_without_resolving(self, resolve, open_socket):
        for url in (
            "file:///news",
            "ftp://example.org/news",
            "https://name@example.org/news",
            "http://example.org:invalid/news",
            "http:///news",
        ):
            with self.subTest(url=url):
                self.assertEqual(read_page(url, "News").status, "unavailable")
        resolve.assert_not_called()
        open_socket.assert_not_called()

    @patch("summarization.public_http.socket.socket")
    @patch("summarization.public_http.socket.getaddrinfo")
    def test_blocks_nonpublic_addresses_and_mixed_dns_answers(self, resolve, open_socket):
        for blocked in (
            "127.0.0.1",
            "10.0.0.1",
            "169.254.0.1",
            "100.64.0.1",
            "224.0.0.1",
            "::1",
            "fc00::1",
            "fe80::1",
            "::ffff:127.0.0.1",
            "2002::1",
        ):
            with self.subTest(blocked=blocked):
                resolve.return_value = [address("93.184.216.34"), address(blocked)]
                reading = read_page("http://example.org/news", "News")
                self.assertEqual(reading.status, "unavailable")
                self.assertEqual(reading.error, "Article URL resolved to a non-public address.")
        open_socket.assert_not_called()

    @patch("summarization.public_http.socket.socket")
    @patch("summarization.public_http.socket.getaddrinfo")
    def test_follows_public_redirect_using_only_validated_ips(self, resolve, open_socket):
        resolve.side_effect = [[address("93.184.216.34")], [address("2606:4700::1111", 443)]]
        redirect = response_socket(
            b"HTTP/1.1 302 Found\r\nLocation: https://publisher.example/news\r\n"
            b"Content-Length: 0\r\n\r\n"
        )
        body = b"<html><body>O Detran-MG divulgou novas orientacoes nesta semana.</body></html>"
        final = response_socket(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n" + body)
        open_socket.side_effect = [redirect, final]
        for handler in PUBLIC_OPENER.handlers:
            if isinstance(handler, PublicHTTPSHandler):
                https = handler
                break
        else:
            self.fail("Public HTTPS handler was not installed.")
        with patch.object(https._context, "wrap_socket", return_value=final) as wrap:
            reading = read_page("http://example.org/news", "News")
        self.assertEqual(reading.status, "extracted")
        self.assertIn("Detran-MG", reading.body)
        redirect.connect.assert_called_once_with(("93.184.216.34", 80))
        final.connect.assert_called_once_with(("2606:4700::1111", 443, 0, 0))
        self.assertEqual(resolve.call_count, 2)
        wrap.assert_called_once_with(final, server_hostname="publisher.example")

    @patch("summarization.public_http.socket.socket")
    @patch("summarization.public_http.socket.getaddrinfo")
    def test_blocks_redirect_to_nonpublic_destination(self, resolve, open_socket):
        resolve.side_effect = [[address("93.184.216.34")], [address("127.0.0.1")]]
        open_socket.return_value = response_socket(
            b"HTTP/1.1 302 Found\r\nLocation: /new-location\r\nContent-Length: 0\r\n\r\n"
        )
        reading = read_page("http://example.org/news", "News")
        self.assertEqual(reading.status, "unavailable")
        self.assertEqual(reading.error, "Article URL resolved to a non-public address.")
        self.assertEqual(resolve.call_count, 2)
        open_socket.assert_called_once()

    @patch(
        "summarization.public_http.socket.getaddrinfo", side_effect=socket.gaierror("DNS failure")
    )
    def test_dns_failure_can_be_retried(self, resolve):
        self.assertEqual(read_page("http://example.org/news", "News").status, "pending")
