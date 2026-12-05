from django.test import SimpleTestCase

from config.celery import app


class CeleryConfigTests(SimpleTestCase):
    def test_app_uses_the_clipping_name(self):
        self.assertEqual(app.main, "clipping")

    def test_autodiscovery_registers_the_collection_tasks(self):
        app.loader.import_default_modules()
        self.assertIn("collection.check_schedule", app.tasks)
        self.assertIn("collection.run_collection_job", app.tasks)
        self.assertIn("articles.refresh_source_icons", app.tasks)

    def test_beat_schedules_the_collection_tick(self):
        entry = app.conf.beat_schedule["collection-check-schedule"]
        self.assertEqual(entry["task"], "collection.check_schedule")
