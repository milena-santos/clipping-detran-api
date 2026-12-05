import json
import os
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.test import SimpleTestCase

from llm import LLM, CompletionError, complete
from llm.groq import Groq, retry_after
from llm.json_response import parse_json_object

MESSAGES = [{"role": "user", "content": "texto da materia"}]


class CompleteTests(SimpleTestCase):
    def test_the_base_call_needs_an_endpoint(self):
        with patch("llm.base.urlopen") as urlopen:
            with self.assertRaises(CompletionError) as caught:
                LLM().complete(MESSAGES)
        urlopen.assert_not_called()
        self.assertEqual(str(caught.exception), "LLM endpoint is not set.")

    def test_groq_uses_its_key_and_its_model(self):
        os.environ["GROQ_API_KEY"] = "groq-secret"
        seen = {}

        def fake(request, timeout):
            seen["url"] = request.full_url
            seen["authorization"] = request.get_header("Authorization")
            seen["user_agent"] = request.get_header("User-agent")
            seen["body"] = request.data.decode()
            seen["timeout"] = timeout
            return Response(
                json.dumps({"choices": [{"message": {"content": "Resumo pronto."}}]}).encode()
            )

        with patch("llm.base.urlopen", side_effect=fake):
            text = complete(MESSAGES, "groq")
        self.assertEqual(text, "Resumo pronto.")
        self.assertEqual(seen["url"], "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(seen["authorization"], "Bearer groq-secret")
        self.assertEqual(seen["user_agent"], "clipping-detran-api")
        self.assertEqual(seen["timeout"], 30)
        self.assertNotIn("groq-secret", seen["body"])
        self.assertEqual(json.loads(seen["body"])["model"], Groq.model)
        self.assertEqual(json.loads(seen["body"])["messages"], MESSAGES)
        self.assertNotIn("response_format", json.loads(seen["body"]))

    def test_sends_a_response_format_when_one_is_given(self):
        os.environ["GROQ_API_KEY"] = "groq-secret"
        seen = {}
        response_format = {"type": "json_schema", "json_schema": {"name": "article_summary"}}

        def fake(request, timeout):
            seen["body"] = request.data.decode()
            return Response(
                json.dumps(
                    {"choices": [{"message": {"content": '{"summary":"Resumo."}'}}]}
                ).encode()
            )

        with patch("llm.base.urlopen", side_effect=fake):
            text = complete(MESSAGES, "groq", response_format)
        self.assertEqual(text, '{"summary":"Resumo."}')
        self.assertEqual(json.loads(seen["body"])["response_format"], response_format)

    def test_rejects_an_empty_completion(self):
        os.environ["GROQ_API_KEY"] = "groq-secret"
        body = json.dumps({"choices": [{"message": {"content": "  "}}]}).encode()
        with patch("llm.base.urlopen", return_value=Response(body)):
            with self.assertRaises(CompletionError) as caught:
                complete(MESSAGES, "groq")
        self.assertEqual(str(caught.exception), "Groq returned an empty completion.")

    def test_redacts_the_key_from_an_http_error(self):
        os.environ["GROQ_API_KEY"] = "groq-secret"
        error = HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            401,
            "Unauthorized",
            hdrs=None,
            fp=BytesIO(b'{"error":{"message":"invalid groq-secret"}}'),
        )
        with patch("llm.base.urlopen", side_effect=error):
            with self.assertRaises(CompletionError) as caught:
                complete(MESSAGES, "groq")
        self.assertNotIn("groq-secret", str(caught.exception))
        self.assertIn("invalid ", str(caught.exception))

    def test_redacts_the_key_from_a_network_error(self):
        os.environ["GROQ_API_KEY"] = "groq-secret"
        with patch("llm.base.urlopen", side_effect=URLError("groq-secret timed out")):
            with self.assertRaises(CompletionError) as caught:
                complete(MESSAGES, "groq")
        self.assertNotIn("groq-secret", str(caught.exception))

    def test_rejects_an_unknown_provider(self):
        with patch("llm.base.urlopen") as urlopen:
            with self.assertRaises(CompletionError) as caught:
                complete(MESSAGES, "anthropic")
        urlopen.assert_not_called()
        self.assertEqual(str(caught.exception), "Unknown LLM provider: anthropic.")

    def test_rejects_a_missing_key(self):
        previous = os.environ.pop("GROQ_API_KEY", None)
        try:
            with self.assertRaises(CompletionError) as caught:
                complete(MESSAGES, "groq")
        finally:
            if previous is not None:
                os.environ["GROQ_API_KEY"] = previous
        self.assertEqual(str(caught.exception), "GROQ_API_KEY is not set.")

    @patch.dict(os.environ, {"GROQ_API_KEY": ""})
    @patch("llm.base.urlopen")
    def test_rejects_an_empty_key_before_making_a_request(self, urlopen):
        with self.assertRaisesMessage(CompletionError, "GROQ_API_KEY is not set."):
            complete(MESSAGES, "groq")
        urlopen.assert_not_called()

    @patch.dict(os.environ, {"GROQ_API_KEY": "groq-secret"})
    def test_malformed_provider_responses_raise_completion_errors(self):
        cases = [
            (b"{broken", "Groq returned invalid JSON."),
            (b"[]", "Groq returned invalid JSON."),
            (b'{"choices":[]}', "Groq returned no choices."),
            (b'{"choices":{"first":{}}}', "Groq returned no choices."),
            (b'{"choices":[null]}', "Groq returned an empty completion."),
            (b'{"choices":[{"message":null}]}', "Groq returned an empty completion."),
            (b'{"choices":[{"message":{"content":42}}]}', "Groq returned an empty completion."),
        ]
        for body, message in cases:
            with self.subTest(body=body):
                with patch("llm.base.urlopen", return_value=Response(body)):
                    with self.assertRaisesMessage(CompletionError, message):
                        complete(MESSAGES, "groq")

    @patch.dict(os.environ, {"GROQ_API_KEY": "groq-secret"})
    def test_uses_safe_error_details_when_the_provider_format_varies(self):
        cases = [
            (b"", "HTTP Error 429: Too Many Requests"),
            (b"Gateway rejected groq-secret", "Gateway rejected"),
            (b'{"error":"Rate limit on groq-secret"}', "Rate limit on"),
            (b'{"error":{}}', '{"error":{}}'),
            (b'{"status":429}', '{"status":429}'),
        ]
        for body, message in cases:
            with self.subTest(body=body):
                error = HTTPError(Groq.endpoint, 429, "Too Many Requests", None, BytesIO(body))
                with patch("llm.base.urlopen", side_effect=error):
                    with self.assertRaisesMessage(CompletionError, message) as caught:
                        complete(MESSAGES, "groq")
                self.assertNotIn("groq-secret", str(caught.exception))


class ProviderResponseTests(SimpleTestCase):
    def test_returns_none_for_non_text_and_non_object_json(self):
        for content in (None, 10, "null", "[]", '"text"'):
            with self.subTest(content=content):
                self.assertIsNone(parse_json_object(content))

    def test_rounds_the_provider_retry_delay_up_to_a_whole_second(self):
        cases = [
            ("Please try again in 1.2s.", 2),
            ("Please try again in 0s.", 1),
            ("Please try again in s.", None),
            ("Please try again in a few seconds.", None),
            ("Too many requests.", None),
        ]
        for message, delay in cases:
            with self.subTest(message=message):
                self.assertEqual(retry_after(message), delay)


class Response:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body
