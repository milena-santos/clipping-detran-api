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

    def test_login_reuses_existing_token(self):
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
        self.assertEqual(first, second)
        self.assertEqual(Token.objects.filter(user=self.user).count(), 1)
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

    def test_me_requires_authentication(self):
        response = self.client.get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, 401)

    def test_me_returns_username_and_email(self):
        self.user.email = "op@example.com"
        self.user.save(update_fields=["email"])
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        response = self.client.get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"username": "op", "email": "op@example.com"},
        )

    def test_me_patch_updates_email(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        response = self.client.patch(
            "/api/v1/auth/me/",
            {"email": " novo@detran.mg.gov.br "},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"username": "op", "email": "novo@detran.mg.gov.br"},
        )
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "novo@detran.mg.gov.br")

    def test_me_patch_rejects_username_change(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        response = self.client.patch(
            "/api/v1/auth/me/",
            {"username": "outro", "email": "op@example.com"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], "op")
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "op")
        self.assertEqual(self.user.email, "op@example.com")

    def test_change_password_requires_authentication(self):
        response = self.client.post("/api/v1/auth/me/password/")
        self.assertEqual(response.status_code, 401)

    def test_change_password_rejects_wrong_current(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        response = self.client.post(
            "/api/v1/auth/me/password/",
            {"current_password": "wrong", "new_password": "another-secret-99"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("secret"))

    def test_change_password_updates_hash_and_keeps_token(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        response = self.client.post(
            "/api/v1/auth/me/password/",
            {"current_password": "secret", "new_password": "another-secret-99"},
            format="json",
        )
        self.assertEqual(response.status_code, 204)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("another-secret-99"))
        self.assertTrue(Token.objects.filter(key=token.key).exists())
        me = self.client.get("/api/v1/auth/me/")
        self.assertEqual(me.status_code, 200)

