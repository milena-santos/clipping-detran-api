from django.db import migrations, models

from providers.google_dates import google_result_date


def backfill_google_dates(apps, schema_editor):
    results = apps.get_model("collection", "SearchResult").objects.using(
        schema_editor.connection.alias
    )
    batch = []
    for result in results.select_related("search_run").iterator(chunk_size=1000):
        if not isinstance(result.raw_item, dict):
            continue
        result.google_date = google_result_date(
            result.raw_item.get("date"), result.search_run.started_at
        )
        if result.google_date is None:
            continue
        batch.append(result)
        if len(batch) == 1000:
            results.bulk_update(batch, ["google_date"])
            batch.clear()
    if batch:
        results.bulk_update(batch, ["google_date"])


class Migration(migrations.Migration):
    dependencies = [("collection", "0010_searchquery_verify_mention")]

    operations = [
        migrations.AddField(
            model_name="collectionjob",
            name="search_on",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="searchresult",
            name="google_date",
            field=models.DateField(blank=True, db_index=True, null=True),
        ),
        migrations.RunPython(backfill_google_dates, migrations.RunPython.noop),
    ]
