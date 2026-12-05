from datetime import date as date_type
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from articles.clipping_dates import filter_clipping_scope
from articles.mentions import MentionStatus, with_mention_status
from articles.models import Article
from articles.serializers import SUMMARY_STATUS_PENDING, SUMMARY_STATUSES, ArticleSerializer
from collection.models import SearchSubject
from summarization.models import ArticleSummary
from summarization.summarize import summarize_one

SAO_PAULO = ZoneInfo("America/Sao_Paulo")


class ArticlePagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


def filter_summary_status(queryset, summary_status):
    if summary_status is None:
        return queryset
    if summary_status not in SUMMARY_STATUSES:
        raise ValidationError({"summary_status": "Invalid value."})
    if summary_status == SUMMARY_STATUS_PENDING:
        return queryset.filter(
            Q(summary__isnull=True) | Q(summary__status=ArticleSummary.Status.PENDING)
        )
    return queryset.filter(summary__status=summary_status)


def filter_mention_status(queryset, mention_status):
    if mention_status is None or mention_status == "all":
        return queryset
    if mention_status not in MentionStatus.values:
        raise ValidationError({"mention_status": "Invalid value."})
    return queryset.filter(mention_status=mention_status)


def parse_civil_day(value, field):
    if value is None:
        return None
    try:
        return date_type.fromisoformat(value)
    except ValueError:
        raise ValidationError({field: "Invalid date."}) from None


def filter_civil_day(queryset, field_name, day):
    if day is None:
        return queryset
    start = datetime(day.year, day.month, day.day, tzinfo=SAO_PAULO)
    end = start + timedelta(days=1)
    lookup = {
        f"{field_name}__gte": start,
        f"{field_name}__lt": end,
    }
    return queryset.filter(**lookup)


class ArticleSummaryView(APIView):
    def get(self, request, pk):
        return self.article_response(pk)

    def post(self, request, pk):
        if summarize_one(pk, timezone.now()) is None:
            raise NotFound()
        return self.article_response(pk)

    def article_response(self, pk):
        queryset = with_mention_status(Article.objects.select_related("summary"))
        article = filter_clipping_scope(queryset, {}, None).filter(pk=pk).first()
        if article is None:
            raise NotFound()
        return Response(ArticleSerializer(article).data)


class ArticleListView(ListAPIView):
    serializer_class = ArticleSerializer
    pagination_class = ArticlePagination

    def get_queryset(self):
        params = self.request.query_params
        queryset = Article.objects.select_related("summary").order_by("-first_discovered_at", "-id")
        subject_id = parse_subject(params.get("subject_id"))
        queryset = with_mention_status(queryset, subject_id)
        queryset = filter_clipping_scope(queryset, params, subject_id)
        queryset = filter_summary_status(queryset, params.get("summary_status"))
        queryset = filter_mention_status(queryset, params.get("mention_status"))
        discovered_on = parse_civil_day(params.get("first_discovered_on"), "first_discovered_on")
        queryset = filter_civil_day(queryset, "first_discovered_at", discovered_on)
        return queryset


def parse_subject(value):
    if value is None:
        return None
    try:
        subject_id = UUID(value)
    except ValueError:
        raise ValidationError({"subject_id": "Invalid subject ID."}) from None
    if not SearchSubject.objects.filter(pk=subject_id).exists():
        raise ValidationError({"subject_id": "Subject does not exist."})
    return subject_id
