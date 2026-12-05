from providers.errors import SearchError
from providers.serpapi import fetch

PROVIDERS = {
    "serpapi": fetch,
}
