from datetime import timedelta

from django.utils import timezone

from articles.models import SourceIcon
from articles.source_icons import fetch_source_icon, source_origin

REFRESH_INTERVAL = timedelta(days=30)
RETRY_INTERVAL = timedelta(days=1)
CLAIM_INTERVAL = timedelta(minutes=2)
FETCH_BATCH_SIZE = 8


def register_sources(urls):
    sources = {}
    now = timezone.now()
    for url in urls:
        source = source_origin(url)
        if source is None:
            continue
        hostname, origin = source
        sources.setdefault(
            hostname, SourceIcon(hostname=hostname, origin=origin, next_fetch_at=now)
        )
    SourceIcon.objects.bulk_create(sources.values(), ignore_conflicts=True)


def refresh_source_icons():
    due = SourceIcon.objects.filter(next_fetch_at__lte=timezone.now()).order_by("next_fetch_at")
    refreshed = 0
    for source in due[:FETCH_BATCH_SIZE]:
        now = timezone.now()
        claim = now + CLAIM_INTERVAL
        row = SourceIcon.objects.filter(pk=source.pk, next_fetch_at=source.next_fetch_at)
        if not row.update(next_fetch_at=claim):
            continue

        png = fetch_source_icon(source.origin)
        now = timezone.now()
        claimed = SourceIcon.objects.filter(pk=source.pk, next_fetch_at=claim)
        if png is None:
            claimed.update(next_fetch_at=now + RETRY_INTERVAL)
            continue
        refreshed += claimed.update(png=png, next_fetch_at=now + REFRESH_INTERVAL)
    return refreshed
