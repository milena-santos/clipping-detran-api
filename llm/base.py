import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from llm.errors import CompletionError
from llm.json_response import parse_json_object

USER_AGENT = "clipping-detran-api"


class LLM:
    endpoint = None
    model = None
    env_key = None

    def complete(self, messages, response_format=None):
        if self.endpoint is None:
            raise CompletionError("LLM endpoint is not set.")
        if self.model is None:
            raise CompletionError("LLM model is not set.")
        if self.env_key is None:
            raise CompletionError("LLM key is not set.")
        api_key = required_key(self.env_key)
        payload = {"model": self.model, "messages": messages}
        if response_format is not None:
            payload["response_format"] = response_format
        body = json.dumps(payload).encode()
        request = Request(
            self.endpoint,
            data=body,
            headers={
                "Authorization": "Bearer " + api_key,
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        label = type(self).__name__
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read().decode()
        except HTTPError as exc:
            raise CompletionError(label + ": " + failure_message(exc, api_key)) from None
        except (URLError, TimeoutError, OSError) as exc:
            raise CompletionError(label + ": " + safe_message(exc, api_key)) from None
        return completion_text(raw, label)


def required_key(name):
    key = os.environ.get(name)
    if key is None:
        raise CompletionError(name + " is not set.")
    if key == "":
        raise CompletionError(name + " is not set.")
    return key


def failure_message(exc, api_key):
    detail = exc.read().decode()
    message = error_message(detail)
    if message is None:
        return safe_message(exc, api_key)
    return safe_message(message, api_key)


def error_message(detail):
    if detail == "":
        return None
    payload = parse_json_object(detail)
    if payload is None:
        return detail
    error = payload.get("error")
    if isinstance(error, str):
        return error
    if not isinstance(error, dict):
        return detail
    message = error.get("message")
    if not message:
        return detail
    return str(message)


def completion_text(raw, label):
    payload = parse_json_object(raw)
    if payload is None:
        raise CompletionError(label + " returned invalid JSON.")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise CompletionError(label + " returned no choices.")
    choice = choices[0]
    if not isinstance(choice, dict):
        raise CompletionError(label + " returned an empty completion.")
    message = choice.get("message")
    if not isinstance(message, dict):
        raise CompletionError(label + " returned an empty completion.")
    content = message.get("content")
    if not isinstance(content, str):
        raise CompletionError(label + " returned an empty completion.")
    if content.strip() == "":
        raise CompletionError(label + " returned an empty completion.")
    return content


def safe_message(exc, api_key):
    return str(exc).replace(api_key, "")
