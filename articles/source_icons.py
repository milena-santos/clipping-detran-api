import re
from html.parser import HTMLParser
from http.client import HTTPException
from io import BytesIO
from time import monotonic
from urllib.error import URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request

from PIL import Image

from summarization.public_http import BlockedDestination, public_opener

HTML_LIMIT = 128 * 1024
ICON_LIMIT = 256 * 1024
ICON_SIZE = 64
MAX_SIDE = 1024
TIMEOUT = 4
FORMATS = ("PNG", "ICO", "JPEG", "GIF", "WEBP")


def source_origin(url):
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    default_port = {"http": 80, "https": 443}[parts.scheme]
    if port is not None and port != default_port:
        return None
    try:
        hostname = parts.hostname.rstrip(".").encode("idna").decode("ascii")
    except UnicodeError:
        return None
    if len(hostname) > 253 or not re.fullmatch(r"[a-z0-9.-]+", hostname):
        return None
    return hostname, f"{parts.scheme}://{hostname}"


def same_site(url, origin):
    target = source_origin(url)
    source = source_origin(origin)
    if target is None or source is None or target[0] != source[0]:
        return False
    if origin.startswith("https:") and not url.startswith("https:"):
        return False
    return True


class IconRedirects(HTTPRedirectHandler):
    max_redirections = 2

    def __init__(self, origin):
        self.origin = origin

    def redirect_request(self, request, response, code, message, headers, url):
        if not same_site(url, self.origin):
            raise BlockedDestination("Icon redirect leaves the source domain.")
        return super().redirect_request(request, response, code, message, headers, url)


class IconLinks(HTMLParser):
    def __init__(self, page_url, origin):
        super().__init__()
        self.page_url = page_url
        self.origin = origin
        self.best = None
        self.score = -2

    def handle_starttag(self, tag, attrs):
        if tag != "link":
            return
        link = dict(attrs)
        if "icon" not in (link.get("rel") or "").lower().split():
            return
        href = link.get("href")
        if not href:
            return
        try:
            url = urljoin(self.page_url, href)
        except ValueError:
            return
        if not same_site(url, self.origin):
            return
        if (link.get("type") or "").lower() == "image/svg+xml":
            return
        score = -1
        for width, height in re.findall(r"(\d{1,4})[xX](\d{1,4})", link.get("sizes") or ""):
            side = min(int(width), int(height))
            if 0 < side <= MAX_SIDE:
                score = max(score, min(side, ICON_SIZE))
        if score > self.score:
            self.best = url
            self.score = score


def read_bytes(response, limit, prefix=False):
    deadline = monotonic() + TIMEOUT
    data = bytearray()
    while len(data) <= limit and monotonic() < deadline:
        chunk = response.read1(min(8192, limit + 1 - len(data)))
        if not chunk:
            return bytes(data)
        data.extend(chunk)
        if prefix and len(data) >= limit:
            return bytes(data[:limit])
    return None


def declared_icon(open_url, origin):
    try:
        request = Request(origin, headers={"Accept": "text/html, application/xhtml+xml"})
        with open_url(request, timeout=TIMEOUT) as response:
            if response.headers.get_content_type() not in ("text/html", "application/xhtml+xml"):
                return None
            parser = IconLinks(response.geturl(), origin)
            html = read_bytes(response, HTML_LIMIT, prefix=True)
            if html is None:
                return None
            parser.feed(html.decode("utf-8", errors="replace"))
            return parser.best
    except (OSError, URLError, ValueError, HTTPException, BlockedDestination):
        return None


def normalized_png(data):
    with Image.open(BytesIO(data), formats=FORMATS) as image:
        if max(image.size) > MAX_SIDE:
            return None
        icon = image.convert("RGBA")
        icon.thumbnail((ICON_SIZE, ICON_SIZE), Image.Resampling.LANCZOS)
        clean = Image.new("RGBA", icon.size)
        clean.paste(icon)
        output = BytesIO()
        clean.save(output, format="PNG")
        return output.getvalue()


def download_icon(open_url, url):
    try:
        with open_url(url, timeout=TIMEOUT) as response:
            data = read_bytes(response, ICON_LIMIT)
        if data:
            return normalized_png(data)
    except (
        OSError,
        URLError,
        ValueError,
        SyntaxError,
        HTTPException,
        Image.DecompressionBombError,
        BlockedDestination,
    ):
        return None
    return None


def fetch_source_icon(origin):
    if source_origin(origin) is None:
        return None
    open_url = public_opener(IconRedirects(origin)).open
    fallback = f"{origin}/favicon.ico"
    declared = declared_icon(open_url, origin)
    if declared and declared != fallback:
        png = download_icon(open_url, declared)
        if png is not None:
            return png
    return download_icon(open_url, fallback)
