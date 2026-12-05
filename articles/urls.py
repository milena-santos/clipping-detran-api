from django.urls import path

from articles.views import ArticleListView, ArticleSummaryView

urlpatterns = [
    path("articles/", ArticleListView.as_view(), name="article-list"),
    path("articles/<uuid:pk>/summary/", ArticleSummaryView.as_view(), name="article-summary"),
]
