from datetime import UTC

from rest_framework import serializers

from articles.icon_display import article_hostname, display_icons
from articles.models import Article
from summarization.models import ArticleSummary

SUMMARY_STATUS_PENDING = "pending"
SUMMARY_STATUSES = (
    "pending",
    "processing",
    "completed",
    "unavailable",
    "failed",
)


class UtcDateTimeField(serializers.DateTimeField):
    def to_representation(self, value):
        if value is None:
            return None
        value = value.astimezone(UTC).replace(microsecond=0)
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")


class ArticleListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        articles = list(data)
        self.context["source_icons"] = display_icons(articles)
        return super().to_representation(articles)


class ArticleSerializer(serializers.ModelSerializer):
    search_result_date = serializers.DateField(read_only=True, default=None)
    first_discovered_at = UtcDateTimeField()
    summary = serializers.SerializerMethodField()
    summary_status = serializers.SerializerMethodField()
    summary_error = serializers.SerializerMethodField()
    mention_status = serializers.CharField(read_only=True)
    mention_evidence = serializers.SerializerMethodField()
    source_icon = serializers.SerializerMethodField()

    class Meta:
        model = Article
        list_serializer_class = ArticleListSerializer
        fields = (
            "id",
            "title",
            "source_name",
            "source_icon",
            "url",
            "search_result_date",
            "first_discovered_at",
            "summary",
            "summary_status",
            "summary_error",
            "mention_status",
            "mention_evidence",
        )

    def get_mention_evidence(self, article):
        if article.mention_in_title is not None:
            return {"text": article.mention_in_title, "location": "title"}
        if article.mention_in_body is not None:
            return {"text": article.mention_in_body, "location": "body"}
        return None

    def get_source_icon(self, article):
        icons = self.context.get("source_icons")
        if icons is None:
            icons = display_icons([article])
        return icons.get(article_hostname(article))

    def get_summary(self, article):
        summary = stored_summary(article)
        if summary is None:
            return None
        if summary.summary == "":
            return None
        return summary.summary

    def get_summary_status(self, article):
        summary = stored_summary(article)
        if summary is None:
            return SUMMARY_STATUS_PENDING
        return summary.status

    def get_summary_error(self, article):
        summary = stored_summary(article)
        if summary is None or not summary.last_error:
            return None
        return summary.last_error


def stored_summary(article):
    try:
        return article.summary
    except ArticleSummary.DoesNotExist:
        return None
