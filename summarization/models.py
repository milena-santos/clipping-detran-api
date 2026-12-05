from datetime import timedelta

from django.db import models


class ArticleText(models.Model):
    MINIMUM_SUMMARY_BODY = 200

    class Status(models.TextChoices):
        PENDING = "pending", "pending"
        EXTRACTED = "extracted", "extracted"
        UNAVAILABLE = "unavailable", "unavailable"

    article = models.OneToOneField(
        "articles.Article",
        on_delete=models.PROTECT,
        related_name="text",
    )
    body = models.TextField(blank=True)
    extracted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    error = models.TextField(blank=True)

    class Meta:
        db_table = "article_texts"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["pending", "extracted", "unavailable"]),
                name="article_text_status_valid",
            ),
        ]

    def __str__(self):
        return f"{self.article_id} {self.status}"


class ArticleSummary(models.Model):
    MAX_ATTEMPTS = 3
    RESERVATION_PERIOD = timedelta(minutes=15)

    class Status(models.TextChoices):
        PENDING = "pending", "pending"
        PROCESSING = "processing", "processing"
        COMPLETED = "completed", "completed"
        UNAVAILABLE = "unavailable", "unavailable"
        FAILED = "failed", "failed"

    article = models.OneToOneField(
        "articles.Article",
        on_delete=models.PROTECT,
        related_name="summary",
    )
    summary = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices)
    model_name = models.CharField(max_length=128, blank=True)
    model_version = models.CharField(max_length=128, blank=True)
    attempt_count = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    reservation_id = models.UUIDField(null=True, blank=True, editable=False)

    class Meta:
        db_table = "article_summaries"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    status__in=["pending", "processing", "completed", "unavailable", "failed"]
                ),
                name="article_summary_status_valid",
            ),
        ]

    def __str__(self):
        return f"{self.article_id} {self.status}"
