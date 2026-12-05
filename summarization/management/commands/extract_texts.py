import logging

from django.core.management.base import BaseCommand
from django.utils import timezone

from summarization.extract import extract_pending

logger = logging.getLogger("clipping.command")


class Command(BaseCommand):
    def handle(self, *args, **options):
        for text in extract_pending(timezone.now()):
            self.stdout.write(f"{text.article_id} {text.status}")
            if text.error != "":
                logger.error("article %s %s %s", text.article_id, text.status, text.error)
