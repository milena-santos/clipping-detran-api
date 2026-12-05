import logging

from django.core.management.base import BaseCommand
from django.utils import timezone

from summarization.summarize import summarize_pending

logger = logging.getLogger("clipping.command")


class Command(BaseCommand):
    def handle(self, *args, **options):
        for summary in summarize_pending(timezone.now()):
            self.stdout.write(f"{summary.article_id} {summary.status}")
            if summary.last_error != "":
                logger.error(
                    "article %s %s %s", summary.article_id, summary.status, summary.last_error
                )
