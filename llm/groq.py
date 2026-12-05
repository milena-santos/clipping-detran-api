import math

from llm.base import LLM


class Groq(LLM):
    endpoint = "https://api.groq.com/openai/v1/chat/completions"
    model = "openai/gpt-oss-120b"
    env_key = "GROQ_API_KEY"


def retry_after(message):
    marker = "try again in "
    start = message.find(marker)
    if start < 0:
        return None
    number = seconds_before_s(message[start + len(marker) :])
    if number is None:
        return None
    seconds = math.ceil(number)
    if seconds < 1:
        return 1
    return seconds


def seconds_before_s(text):
    piece = text.split("s", 1)[0]
    if piece == "":
        return None
    try:
        return float(piece)
    except ValueError:
        return None
