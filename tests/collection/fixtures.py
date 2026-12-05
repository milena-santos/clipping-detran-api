from collection.models import SearchQuery, SearchSubject


def search_query(term, subject=None, **overrides):
    if subject is None:
        subject, _ = SearchSubject.objects.get_or_create(name="Test subject")
    values = {"provider": "serpapi", "lookback_days": 7, "active": True}
    values.update(overrides)
    return SearchQuery.objects.create(term=term, subject=subject, **values)
