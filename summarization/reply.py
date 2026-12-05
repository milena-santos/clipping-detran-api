from llm.errors import CompletionError
from llm.json_response import parse_json_object


def summary_text(content):
    payload = parse_json_object(content)
    if payload is None:
        raise CompletionError("The model did not return a summary.")
    if "summary" not in payload:
        raise CompletionError("The model did not return a summary.")
    summary = payload["summary"]
    if summary is None:
        return None
    if not isinstance(summary, str):
        raise CompletionError("The model did not return a summary.")
    return summary.strip()
