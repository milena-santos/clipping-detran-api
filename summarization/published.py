import json
from datetime import datetime, timezone

ARTICLE_TYPES = {"Article", "NewsArticle", "BlogPosting"}


def page_published_at(document):
    article = first_article(document.jsonld_blocks)
    if article is None:
        return None
    return parsed_published(article.get("datePublished"))


def first_article(blocks):
    for block in blocks:
        found = article_in_block(block)
        if found is not None:
            return found
    return None


def article_in_block(block):
    try:
        payload = json.loads(block)
    except json.JSONDecodeError:
        return None
    return article_in_node(payload)


def article_in_node(node):
    if isinstance(node, list):
        return article_in_list(node)
    if isinstance(node, dict):
        return article_in_dict(node)
    return None


def article_in_list(items):
    for item in items:
        found = article_in_node(item)
        if found is not None:
            return found
    return None


def article_in_dict(node):
    if article_type(node.get("@type")):
        return node
    for child in node.values():
        found = article_in_node(child)
        if found is not None:
            return found
    return None


def article_type(value):
    if isinstance(value, str):
        return type_name(value) in ARTICLE_TYPES
    if isinstance(value, list):
        return listed_article(value)
    return False


def listed_article(values):
    for value in values:
        if not isinstance(value, str):
            continue
        if type_name(value) in ARTICLE_TYPES:
            return True
    return False


def type_name(value):
    name = value.rstrip("/").rsplit("/", 1)[-1]
    return name.rsplit("#", 1)[-1]


def parsed_published(value):
    if not isinstance(value, str):
        return None
    return parse_datetime(value)


def parse_datetime(value):
    text = value.strip()
    if text == "":
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)
