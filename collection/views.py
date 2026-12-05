from django.db.models import Prefetch
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, RetrieveAPIView, UpdateAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from collection.dispatch import request_manual_collection
from collection.models import CollectionJob, CollectionJobEvent, CollectionSchedule, SearchQuery
from collection.serializers import (
    CollectionJobSerializer,
    CollectionRunSerializer,
    CollectionScheduleSerializer,
    JobProgressQuerySerializer,
    SearchQueryCreateSerializer,
    SearchQuerySerializer,
    SearchQueryUpdateSerializer,
)

COLLECTION_ACCEPTED_MESSAGE = (
    "The operation takes a few minutes. Follow progress at GET /api/v1/collections/{id}/."
)


class SearchQueryListView(ListCreateAPIView):
    queryset = SearchQuery.objects.order_by("id")

    def get_serializer_class(self):
        if self.request.method == "POST":
            return SearchQueryCreateSerializer
        return SearchQuerySerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        query = serializer.save()
        return Response(SearchQuerySerializer(query).data, status=status.HTTP_201_CREATED)


class SearchQueryActiveView(UpdateAPIView):
    queryset = SearchQuery.objects.all()
    serializer_class = SearchQueryUpdateSerializer
    http_method_names = ["patch"]

    def patch(self, request, *args, **kwargs):
        query = self.get_object()
        serializer = self.get_serializer(query, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(SearchQuerySerializer(query).data)


class CollectionRunView(APIView):
    def post(self, request):
        serializer = CollectionRunSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        job = request_manual_collection(
            serializer.validated_data.get("subject_ids"),
            serializer.validated_data.get("requested_date"),
        )
        return Response(
            {
                "id": str(job.id),
                "status": job.status,
                "phase": job.phase,
                "subject_ids": job.subject_ids,
                "requested_date": job.requested_date,
                "message": COLLECTION_ACCEPTED_MESSAGE.replace("{id}", str(job.id)),
            },
            status=status.HTTP_202_ACCEPTED,
        )


class CollectionJobDetailView(RetrieveAPIView):
    serializer_class = CollectionJobSerializer

    def get_queryset(self):
        serializer = JobProgressQuerySerializer(data=self.request.query_params)
        serializer.is_valid(raise_exception=True)
        events = CollectionJobEvent.objects.order_by("id")
        cursor = serializer.validated_data.get("after_event")
        if cursor is not None:
            events = events.filter(pk__gt=cursor)
        return CollectionJob.objects.prefetch_related(Prefetch("events", queryset=events))


class CollectionScheduleView(APIView):
    def get(self, request):
        return Response(CollectionScheduleSerializer(CollectionSchedule.load()).data)

    def patch(self, request):
        schedule = CollectionSchedule.load()
        serializer = CollectionScheduleSerializer(schedule, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
