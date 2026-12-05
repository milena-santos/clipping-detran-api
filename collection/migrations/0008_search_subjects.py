import uuid

from django.db import migrations, models
from django.db.models.functions import Lower

DETRAN_TERMS = {
    "detran-mg",
    "detran mg",
    "detran de minas gerais",
    "detran minas gerais",
    "detran mineiro",
    "detran/mg",
}


def group_existing_queries(apps, schema_editor):
    query_model = apps.get_model("collection", "SearchQuery")
    subject_model = apps.get_model("collection", "SearchSubject")
    database = schema_editor.connection.alias
    subjects = subject_model.objects.using(database)
    detran = subjects.create(name="Detran-MG", context="Minas Gerais")
    detran_terms = set()
    for query in query_model.objects.using(database).order_by("id"):
        term = query.term.strip().strip('"').strip().lower()
        if term in DETRAN_TERMS and query.term.lower() not in detran_terms:
            query.subject_id = detran.pk
            detran_terms.add(query.term.lower())
        else:
            base = query.term.strip()[:120] or "Untitled search"
            name = base
            suffix = 2
            while subjects.filter(name__iexact=name).exists():
                ending = f" ({suffix})"
                name = base[: 120 - len(ending)] + ending
                suffix += 1
            query.subject_id = subjects.create(name=name).pk
        query.save(using=database, update_fields=["subject"])
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")


class Migration(migrations.Migration):
    dependencies = [("collection", "0007_collectionjob_dispatch")]

    operations = [
        migrations.CreateModel(
            name="SearchSubject",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("name", models.CharField(max_length=120)),
                ("context", models.CharField(blank=True, max_length=255)),
            ],
            options={
                "db_table": "search_subjects",
                "constraints": [
                    models.UniqueConstraint(Lower("name"), name="search_subject_name_unique")
                ],
            },
        ),
        migrations.AddField(
            model_name="searchquery",
            name="subject",
            field=models.ForeignKey(
                null=True,
                on_delete=models.PROTECT,
                related_name="queries",
                to="collection.searchsubject",
            ),
        ),
        migrations.RunPython(group_existing_queries, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="searchquery",
            name="subject",
            field=models.ForeignKey(
                on_delete=models.PROTECT, related_name="queries", to="collection.searchsubject"
            ),
        ),
        migrations.AddConstraint(
            model_name="searchquery",
            constraint=models.UniqueConstraint(
                Lower("term"), "subject", name="search_subject_term_unique"
            ),
        ),
        migrations.AddField(
            model_name="collectionjob",
            name="subject_ids",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
