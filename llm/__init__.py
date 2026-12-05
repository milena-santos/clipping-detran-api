from llm.base import LLM as LLM
from llm.errors import CompletionError
from llm.groq import Groq

PROVIDERS = {
    "groq": Groq,
}


def complete(messages, provider, response_format=None):
    implementation = PROVIDERS.get(provider)
    if implementation is None:
        raise CompletionError("Unknown LLM provider: " + str(provider) + ".")
    return implementation().complete(messages, response_format)
