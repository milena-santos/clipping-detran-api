import logging
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from collection.collect import collect_active
from collection.models import SearchRun

logger = logging.getLogger("clipping.command")


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--on")

    def handle(self, *args, **options):
        on = parse_on(options["on"])
        for run in collect_active(timezone.now(), on):
            self.stdout.write(f"{run.query.term} {run.status} {run.result_count}")
            if run.status == SearchRun.Status.FAILED:
                logger.error("search run %s failed: %s", run.id, run.error)


def parse_on(value):
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise CommandError("Invalid date.") from None
