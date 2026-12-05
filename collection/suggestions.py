from collection.suggest_prompt import MAX_TERMS, RESPONSE_FORMAT, messages
from llm import complete
from llm.errors import CompletionError
from llm.json_response import parse_json_object


def suggest_terms(name, context):
    content = complete(messages(name, context), "groq", RESPONSE_FORMAT)
    payload = parse_json_object(content)
    if payload is None or not isinstance(payload.get("terms"), list):
        raise CompletionError("The provider returned invalid search terms.")
    suggestions = []
    seen = set()
    for value in payload["terms"]:
        if not isinstance(value, str):
            continue
        phrase = value.strip()
        if phrase and len(phrase) <= 255 and phrase.casefold() not in seen:
            suggestions.append(phrase)
            seen.add(phrase.casefold())
        if len(suggestions) == MAX_TERMS:
            break
    if not suggestions:
        raise CompletionError("The provider returned no usable search terms.")
    return suggestions
