from django.test import TestCase, override_settings


@override_settings(
    CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
)
class CorsHeadersTests(TestCase):
    def test_allows_configured_origin_on_preflight(self):
        response = self.client.options(
            "/api/v1/auth/login/",
            HTTP_ORIGIN="http://localhost:5173",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        )
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://localhost:5173")

    def test_rejects_unknown_origin(self):
        response = self.client.options(
            "/api/v1/auth/login/",
            HTTP_ORIGIN="http://evil.example",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        )
        self.assertNotIn("Access-Control-Allow-Origin", response)
