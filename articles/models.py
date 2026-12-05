import uuid

from django.db import models


class Article(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.TextField()
    source_name = models.TextField()
    url = models.TextField()
    canonical_url = models.TextField(unique=True)
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    first_discovered_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "articles"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(title__regex=r"\S") & models.Q(source_name__regex=r"\S"),
                name="article_title_and_source_present",
            ),
        ]

    def __str__(self):
        return self.title


class SourceIcon(models.Model):
    hostname = models.CharField(max_length=253, primary_key=True)
    origin = models.URLField(max_length=261)
    png = models.BinaryField(null=True)
    next_fetch_at = models.DateTimeField(db_index=True)
