from base64 import b64encode

from articles.models import SourceIcon
from articles.source_icons import source_origin


def article_hostname(article):
    origin = source_origin(article.url)
    if origin is None:
        return None
    return origin[0]


def display_icons(articles):
    hosts = set()
    for article in articles:
        host = article_hostname(article)
        if host is not None:
            hosts.add(host)

    icons = {}
    cached = SourceIcon.objects.filter(pk__in=hosts, png__isnull=False)
    for hostname, png in cached.values_list("hostname", "png"):
        if png:
            encoded = b64encode(png).decode("ascii")
            icons[hostname] = f"data:image/png;base64,{encoded}"
    return icons
