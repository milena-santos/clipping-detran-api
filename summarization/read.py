from html.parser import HTMLParser
from http.client import InvalidURL
from urllib.error import HTTPError, URLError
from urllib.request import Request

from summarization.public_http import INVALID_ARTICLE_URL, BlockedDestination, urlopen

SKIP = {"script", "style", "nav", "header", "footer", "form"}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
VOID = {"meta", "link", "img", "br", "hr", "input", "source", "area", "base", "col", "embed", "wbr"}


class ReadFailure(Exception):
    pass


class Reading:
    def __init__(self, status, body, error, canonical_href=None):
        self.status = status
        self.body = body
        self.error = error
        self.canonical_href = canonical_href


class Document(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.body_parts = []
        self.title_parts = []
        self.in_title = False
        self.canonical_href = ""

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            note_link(self, dict(attrs))
        if tag in VOID:
            return
        self.stack.append(tag)
        if tag == "title":
            self.in_title = True

    def handle_startendtag(self, tag, attrs):
        if tag == "link":
            note_link(self, dict(attrs))

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        while self.stack:
            if self.stack[-1] == tag:
                self.stack.pop()
                return
            self.stack.pop()

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
            return
        if skipped(self.stack):
            return
        self.body_parts.append(data)


def note_link(document, attrs):
    if document.canonical_href != "":
        return
    rel = attrs.get("rel")
    if rel is None:
        return
    if not canonical_rel(rel):
        return
    href = attrs.get("href")
    if href is None:
        return
    text = href.strip()
    if text == "":
        return
    document.canonical_href = text


def canonical_rel(rel):
    for token in rel.split():
        if token.lower() == "canonical":
            return True
    return False


def skipped(stack):
    for tag in stack:
        if tag in SKIP:
            return True
    return False


def read_page(url, title, *, timeout=30):
    try:
        status, content_type, raw = fetch(url, timeout)
    except BlockedDestination as exc:
        return unavailable(str(exc))
    except ReadFailure as exc:
        return pending(str(exc))
    kind = http_kind(status)
    if kind == "pending":
        return pending(f"HTTP {status}")
    if kind == "blocked":
        return unavailable(f"HTTP {status}")
    if kind == "empty":
        return unavailable(f"HTTP {status}")
    if not html_type(content_type):
        return unavailable("Response is not HTML.")
    document = Document()
    document.feed(decode(raw, content_type))
    href = document.canonical_href or None
    body = page_text(document, title)
    if body == "":
        return unavailable("Page has no article text.", href)
    return extracted(body, href)


def fetch(url, timeout):
    try:
        request = Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "pt-BR,pt;q=0.9",
            },
        )
    except ValueError:
        raise BlockedDestination(INVALID_ARTICLE_URL) from None
    try:
        with urlopen(request, timeout=timeout) as response:
            return response.status, header(response, "content-type"), response.read(1_000_000)
    except HTTPError as exc:
        return exc.code, header(exc, "content-type"), read_error_body(exc)
    except (InvalidURL, ValueError):
        raise BlockedDestination(INVALID_ARTICLE_URL) from None
    except (URLError, TimeoutError, OSError) as exc:
        raise ReadFailure(str(exc)) from None


def header(response, name):
    headers = response.headers
    if headers is None:
        return ""
    value = headers.get(name)
    if value is None:
        return ""
    return value


def read_error_body(exc):
    try:
        return exc.read(200_000)
    except OSError:
        return b""


def http_kind(status):
    if 300 <= status < 400:
        return "blocked"
    if status in (404, 410):
        return "empty"
    if status >= 500:
        return "pending"
    if status >= 400:
        return "blocked"
    return ""


def html_type(content_type):
    if content_type == "":
        return True
    if "html" in content_type.lower():
        return True
    return False


def decode(raw, content_type):
    charset = charset_of(content_type)
    if charset == "":
        return raw.decode("utf-8", "replace")
    try:
        return raw.decode(charset)
    except LookupError:
        return raw.decode("utf-8", "replace")


def charset_of(content_type):
    for piece in content_type.split(";")[1:]:
        if "charset=" not in piece.lower():
            continue
        return piece.split("=", 1)[1].strip(" \"'")
    return ""


def page_text(document, title):
    text = collapse(document.body_parts)
    if text == "":
        return ""
    if same(text, title):
        return ""
    page_title = collapse(document.title_parts)
    if page_title == "":
        return text
    if same(text, page_title):
        return ""
    return text


def same(left, right):
    return collapse(left).casefold() == collapse(right).casefold()


def collapse(value):
    if isinstance(value, list):
        value = "".join(value)
    return " ".join(value.split())


def pending(error):
    return Reading("pending", "", error)


def unavailable(error, canonical_href=None):
    return Reading("unavailable", "", error, canonical_href)


def extracted(body, canonical_href=None):
    return Reading("extracted", body, "", canonical_href)
