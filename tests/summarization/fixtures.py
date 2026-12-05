from datetime import datetime, timezone

from articles.models import Article
from collection.models import SearchResult, SearchRun, SearchSubject
from summarization.models import ArticleText
from tests.collection.fixtures import search_query

DEFAULT_URL = "https://example.com/noticia"
DEFAULT_DISCOVERED_AT = datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc)
DEFAULT_EXECUTED_AT = datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc)


def article(
    url=DEFAULT_URL,
    discovered_at=DEFAULT_DISCOVERED_AT,
    title="Detran-MG divulga o calendário",
    source_name="Agência Minas",
    canonical_url=None,
    **extra,
):
    if canonical_url is None:
        canonical_url = url
    values = {
        "title": title,
        "source_name": source_name,
        "url": url,
        "canonical_url": canonical_url,
        "first_discovered_at": discovered_at,
    }
    values.update(extra)
    return Article.objects.create(**values)


def http_response(body, status=200, content_type="text/html"):
    class Page:
        def __init__(self):
            self.status = status
            self.headers = {"content-type": content_type}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, limit):
            return body.encode()

    return Page()


def article_html(*, canonical="", head=""):
    link = ""
    if canonical != "":
        link = f'<link rel="canonical" href="{canonical}">'
    return (
        "<html><head>"
        + head
        + link
        + "</head><body><article><p>O CRLV passa a valer em novembro.</p></article></body></html>"
    )


def search_run(at=DEFAULT_EXECUTED_AT):
    subject = SearchSubject.objects.create(name=f"Test search {SearchSubject.objects.count()}")
    query = search_query("Detran-MG", subject)
    return SearchRun.objects.create(
        query=query,
        started_at=at,
        window_start=at,
        window_end=at,
    )


def search_result(created, run=None, position=1, raw_item=None, at=DEFAULT_EXECUTED_AT):
    if run is None:
        run = search_run(at=at)
    if raw_item is None:
        raw_item = {"link": created.url}
    return SearchResult.objects.create(
        search_run=run,
        article=created,
        position=position,
        raw_item=raw_item,
    )


def extracted_text(
    created,
    body="",
    status=ArticleText.Status.EXTRACTED,
    error="",
    at=DEFAULT_EXECUTED_AT,
):
    return ArticleText.objects.create(
        article=created,
        body=body,
        status=status,
        error=error,
        extracted_at=at,
    )
