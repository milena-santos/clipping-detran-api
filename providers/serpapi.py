import json
import os
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from providers.errors import SearchError

ENDPOINT = "https://serpapi.com/search.json"
PAGE_SIZE = 10
MAX_PAGES = 10
NO_RESULTS = "Google hasn't returned any results for this query."


def fetch(term, start_day, end_day):
    api_key = os.environ["SERPAPI_API_KEY"]
    pages = []
    parameters = []
    start = 0
    while True:
        params = public_params(term, start_day, end_day, start)
        parameters.append(params)
        try:
            page = request_page(params, api_key)
        except SearchError as exc:
            if str(exc) == NO_RESULTS:
                return collected(parameters, pages)
            exc.parameters = parameters
            exc.pages = pages
            exc.result_count = organic_count(pages)
            raise
        pages.append(redact(page, api_key))
        following = next_start(page, start)
        if following is None:
            return collected(parameters, pages)
        start = following


def collected(parameters, pages):
    return {
        "parameters": parameters,
        "pages": pages,
        "items": organic_items(pages),
        "result_count": organic_count(pages),
    }


def public_params(term, start_day, end_day, start):
    return {
        "engine": "google",
        "q": term,
        "gl": "br",
        "hl": "pt-br",
        "start": start,
        "tbs": date_filter(start_day, end_day),
    }


def date_filter(start_day, end_day):
    return f"cdr:1,cd_min:{start_day:%m/%d/%Y},cd_max:{end_day:%m/%d/%Y}"


def request_page(params, api_key):
    query = dict(params)
    query["api_key"] = api_key
    url = ENDPOINT + "?" + urlencode(query)
    try:
        with urlopen(url, timeout=30) as response:
            body = response.read().decode()
    except (URLError, TimeoutError) as exc:
        raise SearchError(safe_message(exc, api_key)) from None
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise SearchError("SerpApi returned invalid JSON.") from None
    error = payload.get("error")
    if error:
        raise SearchError(safe_message(error, api_key)) from None
    return payload


def next_start(page, start):
    organic = page.get("organic_results") or []
    if len(organic) == 0:
        return None
    pagination = page.get("serpapi_pagination") or {}
    if "next" not in pagination:
        return None
    if start + PAGE_SIZE >= PAGE_SIZE * MAX_PAGES:
        return None
    return start + PAGE_SIZE


def organic_count(pages):
    count = 0
    for page in pages:
        count += len(page.get("organic_results") or [])
    return count


def organic_items(pages):
    items = []
    for page in pages:
        for item in page.get("organic_results") or []:
            link = item.get("link")
            if not link:
                continue
            items.append(
                {
                    "title": item.get("title"),
                    "source": item.get("source"),
                    "link": link,
                    "raw": item,
                }
            )
    return items


def redact(value, secret):
    if isinstance(value, str):
        return value.replace(secret, "")
    if isinstance(value, list):
        items = []
        for item in value:
            items.append(redact(item, secret))
        return items
    if isinstance(value, dict):
        items_by_key = {}
        for key, item in value.items():
            items_by_key[key] = redact(item, secret)
        return items_by_key
    return value


def safe_message(exc, api_key):
    return str(exc).replace(api_key, "")
