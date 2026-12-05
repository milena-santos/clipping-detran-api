import re
from uuid import UUID

from django.db.models import Q

from articles.models import Article
from collection.models import CollectionJobEvent

ARTICLE_URL = re.compile(r"https?://\S+")


def article_reference(event):
    article_id = event.detail.get("article_id")
    if article_id:
        try:
            article_id = UUID(str(article_id))
        except ValueError:
            article_id = None
    url = event.detail.get("url")
    if not url:
        match = ARTICLE_URL.search(event.message)
        if match:
            url = match.group().rstrip(".,")
    return article_id, url


def saved_article_titles(events):
    ids = set()
    urls = set()
    references = {}
    for event in events:
        if event.stage != CollectionJobEvent.Stage.SUMMARIZE or event.detail.get("title"):
            continue
        article_id, url = article_reference(event)
        references[event.pk] = (article_id, url)
        if article_id:
            ids.add(article_id)
        if url:
            urls.add(url)

    by_id = {}
    by_url = {}
    articles = Article.objects.filter(
        Q(pk__in=ids) | Q(url__in=urls) | Q(canonical_url__in=urls)
    ).only("title", "url", "canonical_url")
    for article in articles:
        by_id[article.pk] = article.title
        by_url[article.url] = article.title
        by_url[article.canonical_url] = article.title

    titles = {}
    for event_id, (article_id, url) in references.items():
        title = by_id.get(article_id) or by_url.get(url)
        if title:
            titles[event_id] = title
    return titles
