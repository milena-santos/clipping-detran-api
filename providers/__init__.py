from providers.errors import SearchError as SearchError
from providers.serpapi import fetch

PROVIDERS = {
    "serpapi": fetch,
}
