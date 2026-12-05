from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.authtoken.models import Token


class ApiTokenTests(TestCase):
    def test_stores_a_token_for_a_user(self):
        user = get_user_model().objects.create_user(username="op", password="secret")
        token = Token.objects.create(user=user)
        self.assertEqual(Token.objects.get(key=token.key).user_id, user.id)
