import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("articles", "0001_initial"),
        ("summarization", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="ArticleSummary",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("summary", models.TextField(blank=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "pending"),
                            ("processing", "processing"),
                            ("completed", "completed"),
                            ("unavailable", "unavailable"),
                            ("failed", "failed"),
                        ],
                        max_length=16,
                    ),
                ),
                ("model_name", models.CharField(blank=True, max_length=128)),
                ("model_version", models.CharField(blank=True, max_length=128)),
                ("attempt_count", models.PositiveIntegerField(default=0)),
                ("last_error", models.TextField(blank=True)),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                (
                    "article",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="summary",
                        to="articles.article",
                    ),
                ),
            ],
            options={
                "db_table": "article_summaries",
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            (
                                "status__in",
                                ["pending", "processing", "completed", "unavailable", "failed"],
                            )
                        ),
                        name="article_summary_status_valid",
                    )
                ],
            },
        ),
    ]
