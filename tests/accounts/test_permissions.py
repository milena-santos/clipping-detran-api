from django.test import TestCase
from rest_framework.test import APIClient

from tests.api import authenticated_client


class ResourceAuthTests(TestCase):
    def test_resources_reject_missing_token(self):
        client = APIClient()
        paths = [
            ("get", "/api/v1/articles/"),
            ("get", "/api/v1/search-queries/"),
            ("post", "/api/v1/search-queries/"),
            ("post", "/api/v1/collections/"),
            ("get", "/api/v1/collections/00000000-0000-4000-8000-000000000000/"),
            ("get", "/api/v1/collection-schedule/"),
            ("post", "/api/v1/auth/logout/"),
            ("get", "/api/v1/auth/me/"),
            ("patch", "/api/v1/auth/me/"),
            ("post", "/api/v1/auth/me/password/"),
        ]
        for method, path in paths:
            with self.subTest(path=path):
                response = getattr(client, method)(path)
                self.assertEqual(response.status_code, 401)

    def test_login_stays_open(self):
        response = APIClient().post(
            "/api/v1/auth/login/",
            {"username": "missing", "password": "missing"},
            format="json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid credentials.")

    def test_articles_accept_a_valid_token(self):
        client, _, _ = authenticated_client()
        response = client.get("/api/v1/articles/")
        self.assertEqual(response.status_code, 200)
