import json
import os
from io import BytesIO
from urllib.error import HTTPError, URLError
from unittest.mock import patch

from django.test import SimpleTestCase

from llm import LLM, CompletionError, complete
from llm.groq import Groq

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
        self.assertEqual(seen["user_agent"], "clipping-demo")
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


class Response:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body
