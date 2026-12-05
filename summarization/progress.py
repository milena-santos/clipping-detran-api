from summarization.models import ArticleSummary, ArticleText


READ_LABELS = {
    ArticleText.Status.EXTRACTED: "Text extracted",
    ArticleText.Status.PENDING: "Reading deferred to another run",
    ArticleText.Status.UNAVAILABLE: "Text unavailable",
}

SUMMARY_LABELS = {
    ArticleSummary.Status.COMPLETED: "Summary ready",
    ArticleSummary.Status.PENDING: "Summary pending for another run",
    ArticleSummary.Status.PROCESSING: "Another attempt is in progress",
    ArticleSummary.Status.UNAVAILABLE: "Not enough text to summarize",
    ArticleSummary.Status.FAILED: "Could not generate the summary",
}


def report_article(on_event, article, step, message, **detail):
    if on_event is None:
        return
    on_event(
        "summarize",
        message,
        {"step": step, "title": article.title, "article_id": str(article.pk), **detail},
    )
