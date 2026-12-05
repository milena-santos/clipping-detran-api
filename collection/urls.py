from django.urls import path

from collection.subject_api import SubjectListView, SubjectSuggestionsView
from collection.views import (
    CollectionJobDetailView,
    CollectionRunView,
    CollectionScheduleView,
    SearchQueryActiveView,
    SearchQueryListView,
)

urlpatterns = [
    path("search-subjects/", SubjectListView.as_view(), name="search-subjects"),
    path(
        "search-subjects/suggestions/", SubjectSuggestionsView.as_view(), name="subject-suggestions"
    ),
    path("search-queries/", SearchQueryListView.as_view(), name="search-query-list"),
    path("search-queries/<uuid:pk>/", SearchQueryActiveView.as_view(), name="search-query-active"),
    path("collections/", CollectionRunView.as_view(), name="collection-run"),
    path("collections/<uuid:pk>/", CollectionJobDetailView.as_view(), name="collection-job"),
    path("collection-schedule/", CollectionScheduleView.as_view(), name="collection-schedule"),
]
