from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers

from collection.models import (
    MAX_DAILY_RUNS,
    CollectionJob,
    CollectionJobEvent,
    CollectionSchedule,
    SearchQuery,
    SearchSubject,
)
from collection.verification import default_mention_verification
from collection.window import SAO_PAULO

SCHEDULE_TIMEZONE = "America/Sao_Paulo"


class SearchQuerySerializer(serializers.ModelSerializer):
    class Meta:
        model = SearchQuery
        fields = ("id", "subject", "term", "provider", "lookback_days", "active", "verify_mention")


def validate_search_term(value):
    for character in value:
        if character.isalnum():
            return value
    raise serializers.ValidationError("A search term must contain a letter or number.")


class SearchQueryCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = SearchQuery
        fields = ("subject", "term", "verify_mention")

    def validate_term(self, value):
        return validate_search_term(value)

    def create(self, validated_data):
        validated_data.setdefault(
            "verify_mention",
            default_mention_verification(validated_data["subject"], validated_data["term"]),
        )
        try:
            with transaction.atomic():
                return SearchQuery.objects.create(
                    **validated_data, provider="serpapi", lookback_days=7, active=True
                )
        except IntegrityError:
            raise serializers.ValidationError({"term": "This term already exists."}) from None


class CollectionRunSerializer(serializers.Serializer):
    requested_date = serializers.DateField(required=False)

    def validate_requested_date(self, value):
        if value > timezone.localdate(timezone=SAO_PAULO):
            raise serializers.ValidationError("Search date cannot be in the future.")
        return value

    subject_ids = serializers.ListField(
        child=serializers.UUIDField(), min_length=1, max_length=50, required=False
    )

    def validate_subject_ids(self, values):
        ids = set(values)
        subjects = SearchSubject.objects.filter(pk__in=ids)
        if subjects.count() != len(ids):
            raise serializers.ValidationError("One or more subjects do not exist.")
        result = []
        for subject_id in sorted(ids):
            result.append(str(subject_id))
        return result


class JobProgressQuerySerializer(serializers.Serializer):
    after_event = serializers.IntegerField(min_value=0, required=False)


class SearchQueryUpdateSerializer(serializers.ModelSerializer):
    active = serializers.BooleanField(required=False)
    verify_mention = serializers.BooleanField(required=False)

    class Meta:
        model = SearchQuery
        fields = ("active", "verify_mention")

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide active or verify_mention.")
        return attrs


class CollectionScheduleSerializer(serializers.ModelSerializer):
    run_times = serializers.ListField(
        child=serializers.RegexField(r"\A(?:[01][0-9]|2[0-3]):[0-5][0-9]\Z"),
        max_length=MAX_DAILY_RUNS,
    )
    timezone = serializers.SerializerMethodField()

    class Meta:
        model = CollectionSchedule
        fields = ("run_times", "timezone")

    def validate_run_times(self, values):
        if len(set(values)) != len(values):
            raise serializers.ValidationError("Scheduled times must be distinct.")
        return sorted(values)

    def get_timezone(self, schedule):
        return SCHEDULE_TIMEZONE


class CollectionJobEventSerializer(serializers.ModelSerializer):
    detail = serializers.SerializerMethodField()

    class Meta:
        model = CollectionJobEvent
        fields = ("id", "created_at", "stage", "message", "detail")

    def get_detail(self, event):
        title = self.context.get("event_titles", {}).get(event.pk)
        if title:
            return {**event.detail, "title": title}
        return event.detail


class CollectionJobSerializer(serializers.ModelSerializer):
    events = serializers.SerializerMethodField()

    def get_events(self, job):
        from collection.event_titles import saved_article_titles

        events = list(job.events.all())
        return CollectionJobEventSerializer(
            events, many=True, context={"event_titles": saved_article_titles(events)}
        ).data

    class Meta:
        model = CollectionJob
        fields = (
            "id",
            "status",
            "phase",
            "requested_date",
            "started_at",
            "finished_at",
            "error",
            "collection_result",
            "subject_ids",
            "events",
        )
