from django.core.management.base import BaseCommand
from django.utils import timezone

from collection.schedule import start_if_due


class Command(BaseCommand):
    def handle(self, *args, **options):
        job = start_if_due(timezone.now())
        if job is None:
            self.stdout.write("skipped")
            return
        self.stdout.write(f"registered {job.id}")
