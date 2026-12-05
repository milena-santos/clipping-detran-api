from datetime import date
from uuid import UUID

from django.db.models import Exists, OuterRef, Subquery
from rest_framework.exceptions import ValidationError

from collection.models import CollectionJob, SearchResult


def filter_clipping_scope(queryset, params, subject_id):
    clipping_on = params.get("clipping_on")
    job_id = params.get("collection_job_id")
    results = SearchResult.objects.filter(article_id=OuterRef("pk"))
    if subject_id is not None:
        results = results.filter(search_run__query__subject_id=subject_id)
    if clipping_on is not None:
        try:
            day = date.fromisoformat(clipping_on)
        except ValueError:
            raise ValidationError({"clipping_on": "Invalid date."}) from None
        results = results.filter(search_result_date=day)
    if job_id is not None:
        try:
            job_pk = UUID(job_id)
        except ValueError:
            raise ValidationError({"collection_job_id": "Invalid collection job ID."}) from None
        job = CollectionJob.objects.filter(pk=job_pk).first()
        if job is None:
            raise ValidationError({"collection_job_id": "Collection job does not exist."})
        if job.started_at is None:
            return queryset.none()
        results = results.filter(search_run__started_at=job.started_at)
    dated = results.filter(search_result_date__isnull=False).order_by("-search_result_date")
    if clipping_on is not None or job_id is not None:
        queryset = queryset.filter(Exists(results))
    return queryset.annotate(search_result_date=Subquery(dated.values("search_result_date")[:1]))
