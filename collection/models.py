import uuid

from django.db import models
from django.db.models.functions import Lower


class SearchSubject(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    context = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "search_subjects"
        constraints = [
            models.UniqueConstraint(Lower("name"), name="search_subject_name_unique"),
        ]

    def __str__(self):
        return self.name


class SearchQuery(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    term = models.CharField(max_length=255)
    provider = models.CharField(max_length=32)
    lookback_days = models.PositiveSmallIntegerField()
    active = models.BooleanField()
    verify_mention = models.BooleanField(default=True)
    subject = models.ForeignKey(SearchSubject, on_delete=models.PROTECT, related_name="queries")

    class Meta:
        db_table = "search_queries"
        constraints = [
            models.UniqueConstraint(Lower("term"), "subject", name="search_subject_term_unique"),
        ]

    def __str__(self):
        return self.term


class SearchRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "running"
        SUCCEEDED = "succeeded", "succeeded"
        FAILED = "failed", "failed"

    query = models.ForeignKey(SearchQuery, on_delete=models.PROTECT, related_name="runs")
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    window_start = models.DateTimeField()
    window_end = models.DateTimeField()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING)
    request_parameters = models.JSONField(default=dict)
    raw_response = models.JSONField(null=True, blank=True)
    result_count = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)

    class Meta:
        db_table = "search_runs"
        indexes = [
            models.Index(fields=["started_at"]),
        ]

    def __str__(self):
        return f"{self.query_id} @ {self.started_at:%Y-%m-%d %H:%M}"


class SearchResult(models.Model):
    search_run = models.ForeignKey(SearchRun, on_delete=models.CASCADE, related_name="results")
    article = models.ForeignKey(
        "articles.Article",
        on_delete=models.PROTECT,
        related_name="search_results",
    )
    position = models.PositiveIntegerField()
    raw_item = models.JSONField()
    search_result_date = models.DateField(null=True, blank=True, db_index=True)

    class Meta:
        db_table = "search_results"
        constraints = [
            models.UniqueConstraint(
                fields=["search_run", "article"],
                name="search_result_run_article_uniq",
            ),
        ]

    def __str__(self):
        return f"{self.search_run_id} -> {self.article_id}"


MAX_DAILY_RUNS = 3


class CollectionSchedule(models.Model):
    run_times = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "collection_schedules"

    @classmethod
    def load(cls):
        row = cls.objects.order_by("id").first()
        if row is not None:
            return row
        row, _ = cls.objects.get_or_create(pk=1)
        return row

    def __str__(self):
        if not self.run_times:
            return "unscheduled"
        return ", ".join(self.run_times)


class CollectionJob(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "pending"
        RUNNING = "running", "running"
        SUCCEEDED = "succeeded", "succeeded"
        PARTIAL = "partial", "partial"
        NO_ACTIVE_QUERIES = "no_active_queries", "no_active_queries"
        FAILED = "failed", "failed"

    class Phase(models.TextChoices):
        QUEUED = "queued", "queued"
        COLLECTING = "collecting", "collecting"
        SUMMARIZING = "summarizing", "summarizing"
        DONE = "done", "done"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(max_length=17, choices=Status.choices, default=Status.PENDING)
    phase = models.CharField(max_length=16, choices=Phase.choices, default=Phase.QUEUED)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)
    celery_task_id = models.CharField(max_length=255, blank=True)
    collection_result = models.JSONField(null=True, blank=True)
    requested_date = models.DateField(null=True, blank=True)
    scheduled_for = models.DateField(null=True, blank=True)
    scheduled_time = models.CharField(max_length=5, null=True, blank=True)
    next_dispatch_at = models.DateTimeField(null=True, blank=True)
    subject_ids = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "collection_jobs"
        indexes = [
            models.Index(fields=["started_at"]),
            models.Index(fields=["status", "next_dispatch_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["scheduled_for", "scheduled_time"], name="unique_daily_collection_time"
            ),
        ]

    def __str__(self):
        return f"{self.id} {self.status}/{self.phase}"


class CollectionJobEvent(models.Model):
    class Stage(models.TextChoices):
        COLLECT = "collect", "collect"
        SUMMARIZE = "summarize", "summarize"

    job = models.ForeignKey(CollectionJob, on_delete=models.CASCADE, related_name="events")
    created_at = models.DateTimeField()
    stage = models.CharField(max_length=16, choices=Stage.choices)
    message = models.CharField(max_length=512)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "collection_job_events"
        ordering = ["created_at", "id"]
        indexes = [
            models.Index(fields=["job", "created_at"]),
        ]

    def __str__(self):
        return f"{self.stage}: {self.message}"
