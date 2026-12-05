from django.db.models import Case, CharField, Exists, Func, OuterRef, Q, TextChoices, Value, When
from django.db.models.functions import Concat, Lower, StrIndex, Trim

from collection.models import SearchQuery, SearchResult
from summarization.models import ArticleText


class MentionStatus(TextChoices):
    MATCHED = "matched", "Mention found"
    NOT_MATCHED = "not_matched", "No mention found"
    UNVERIFIED = "unverified", "Could not verify"


def phrase(expression):
    words = Trim(
        Func(
            Lower(expression),
            Value(r"[^[:alnum:]]+"),
            Value(" "),
            Value("g"),
            function="regexp_replace",
            output_field=CharField(),
        )
    )
    return Concat(Value(" "), words, Value(" "))


def with_mention_status(queryset, subject_id=None):
    links = SearchResult.objects.filter(article_id=OuterRef("pk"))
    if subject_id is not None:
        links = links.filter(search_run__query__subject_id=subject_id)
        queryset = queryset.filter(Exists(links))
        terms = SearchQuery.objects.filter(subject_id=subject_id)
    else:
        terms = SearchQuery.objects.filter(
            subject__queries__runs__results__article_id=OuterRef("pk")
        )
    terms = terms.alias(needle=phrase("term")).exclude(needle="  ")
    terms = terms.alias(
        in_title=StrIndex(phrase(OuterRef("title")), phrase("term")),
        in_body=StrIndex(phrase(OuterRef("text__body")), phrase("term")),
    )
    has_body = Q(text__status=ArticleText.Status.EXTRACTED, text__body__regex=r"\S")
    mention_found = Q(Exists(terms.filter(in_title__gt=0))) | (
        has_body & Q(Exists(terms.filter(in_body__gt=0)))
    )
    return queryset.annotate(
        mention_status=Case(
            When(mention_found, then=Value(MentionStatus.MATCHED)),
            When(has_body & Q(Exists(terms)), then=Value(MentionStatus.NOT_MATCHED)),
            default=Value(MentionStatus.UNVERIFIED),
            output_field=CharField(),
        )
    )
