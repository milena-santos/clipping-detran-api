from django.db import IntegrityError, transaction
from rest_framework import serializers, status
from rest_framework.exceptions import APIException
from rest_framework.generics import ListCreateAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from collection.models import SearchQuery, SearchSubject
from collection.serializers import SearchQuerySerializer, validate_search_term
from collection.suggestions import MAX_TERMS, suggest_terms
from collection.verification import default_mention_verification
from llm.errors import CompletionError


class SubjectInput(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    context = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class SubjectCreate(SubjectInput):
    terms = serializers.ListField(
        child=serializers.CharField(max_length=255), min_length=1, max_length=MAX_TERMS
    )

    def validate_terms(self, values):
        seen = set()
        for value in values:
            validate_search_term(value)
            key = value.casefold()
            if key in seen:
                raise serializers.ValidationError("Search terms must be distinct.")
            seen.add(key)
        return values

    def create(self, validated_data):
        terms = validated_data.pop("terms")
        try:
            with transaction.atomic():
                subject = SearchSubject.objects.create(**validated_data)
                for term in terms:
                    SearchQuery.objects.create(
                        subject=subject,
                        term=term,
                        provider="serpapi",
                        lookback_days=7,
                        active=True,
                        verify_mention=default_mention_verification(subject, term),
                    )
        except IntegrityError:
            raise serializers.ValidationError({"name": "This subject already exists."}) from None
        return subject


class SubjectSerializer(serializers.ModelSerializer):
    queries = SearchQuerySerializer(many=True, read_only=True)

    class Meta:
        model = SearchSubject
        fields = ("id", "name", "context", "queries")


class SubjectListView(ListCreateAPIView):
    queryset = SearchSubject.objects.order_by("name", "id").prefetch_related("queries")
    serializer_class = SubjectSerializer

    def create(self, request, *args, **kwargs):
        serializer = SubjectCreate(data=request.data)
        serializer.is_valid(raise_exception=True)
        subject = serializer.save()
        return Response(SubjectSerializer(subject).data, status=status.HTTP_201_CREATED)


class SuggestionsUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Search suggestions are temporarily unavailable."


class SubjectSuggestionsView(APIView):
    def post(self, request):
        serializer = SubjectInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            terms = suggest_terms(**serializer.validated_data)
        except CompletionError:
            raise SuggestionsUnavailable() from None
        return Response({"terms": terms})
