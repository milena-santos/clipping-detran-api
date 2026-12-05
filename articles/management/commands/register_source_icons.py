from itertools import batched

from django.core.management.base import BaseCommand

from articles.icon_cache import register_sources
from articles.models import Article


class Command(BaseCommand):
    help = "Register the domains of stored articles for icon discovery."

    def handle(self, *args, **options):
        urls = Article.objects.order_by("pk").values_list("url", flat=True).iterator()
        for batch in batched(urls, 500):  # noqa: B911
            register_sources(batch)
        self.stdout.write("Source domains registered.")
