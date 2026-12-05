from django.db.models import (
    Case,
    CharField,
    Exists,
    Func,
    OuterRef,
    Q,
    Subquery,
    TextChoices,
    Value,
    When,
)
from django.db.models.functions import Concat, Length, Lower, Replace, Trim

from collection.models import SearchQuery, SearchResult
from summarization.models import ArticleText


class MentionStatus(TextChoices):
    MATCHED = "matched", "Mention found"
    NOT_MATCHED = "not_matched", "No mention found"
    UNVERIFIED = "unverified", "Could not verify"


def phrase_pattern():
    words = Trim(
        Func(
            Lower("term"),
            Value(r"[^[:alnum:]]+"),
            Value(" "),
            Value("g"),
            function="regexp_replace",
            output_field=CharField(),
        )
    )
    return Concat(
        Value(r"(?i)(?<![[:alnum:]])"),
        Replace(words, Value(" "), Value("[[:blank:]/_‐‑–—-]+")),
        Value(r"(?![[:alnum:]])"),
    )


def matched_fragment(field):
    return Func(
        OuterRef(field), phrase_pattern(), function="regexp_substr", output_field=CharField()
    )


def evidence(terms, field):
    matches = terms.annotate(fragment=matched_fragment(field)).filter(fragment__isnull=False)
    return Subquery(matches.order_by(Length("term").desc(), "pk").values("fragment")[:1])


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
    terms = terms.filter(verify_mention=True, term__regex=r"[[:alnum:]]")
    has_body = Q(text__status=ArticleText.Status.EXTRACTED, text__body__regex=r"\S")
    queryset = queryset.annotate(
        mention_in_title=evidence(terms, "title"),
        mention_in_body=Case(
            When(has_body, then=evidence(terms, "text__body")), output_field=CharField()
        ),
    )
    mention_found = Q(mention_in_title__isnull=False) | Q(mention_in_body__isnull=False)
    return queryset.annotate(
        mention_status=Case(
            When(mention_found, then=Value(MentionStatus.MATCHED)),
            When(has_body & Q(Exists(terms)), then=Value(MentionStatus.NOT_MATCHED)),
            default=Value(MentionStatus.UNVERIFIED),
            output_field=CharField(),
        )
    )
