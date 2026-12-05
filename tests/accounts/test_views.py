from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import AuthenticationEvent


class AuthApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = get_user_model().objects.create_user(
            username="op",
            password="secret",
        )

    def test_login_returns_a_token(self):
        response = self.client.post(
            "/api/v1/auth/login/",
            {"username": "op", "password": "secret"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        token = response.json()["token"]
        self.assertEqual(Token.objects.get(key=token).user_id, self.user.id)
        event = AuthenticationEvent.objects.get()
        self.assertEqual(event.user_id, self.user.id)
        self.assertEqual(event.username, "op")
        self.assertEqual(event.action, AuthenticationEvent.Action.LOGIN)
        self.assertIsNotNone(event.occurred_at)

    def test_login_rejects_bad_password(self):
        response = self.client.post(
            "/api/v1/auth/login/",
            {"username": "op", "password": "wrong"},
            format="json",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(Token.objects.count(), 0)
        self.assertFalse(AuthenticationEvent.objects.exists())

    def test_login_rotates_the_token(self):
        first = self.client.post(
            "/api/v1/auth/login/",
            {"username": "op", "password": "secret"},
            format="json",
        ).json()["token"]
        second = self.client.post(
            "/api/v1/auth/login/",
            {"username": "op", "password": "secret"},
            format="json",
        ).json()["token"]
        self.assertNotEqual(first, second)
        self.assertFalse(Token.objects.filter(key=first).exists())
        self.assertTrue(Token.objects.filter(key=second).exists())
        self.assertEqual(AuthenticationEvent.objects.filter(action="login").count(), 2)

    def test_logout_requires_authentication(self):
        response = self.client.post("/api/v1/auth/logout/")
        self.assertEqual(response.status_code, 401)
        self.assertFalse(AuthenticationEvent.objects.exists())

    def test_logout_deletes_the_token(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        response = self.client.post("/api/v1/auth/logout/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Token.objects.filter(key=token.key).exists())
        event = AuthenticationEvent.objects.get()
        self.assertEqual(event.user_id, self.user.id)
        self.assertEqual(event.action, AuthenticationEvent.Action.LOGOUT)
        self.user.delete()
        event.refresh_from_db()
        self.assertIsNone(event.user_id)
        self.assertEqual(event.username, "op")
