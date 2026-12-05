import json
import os
from datetime import date
from unittest.mock import patch

from django.test import SimpleTestCase

from providers.serpapi import fetch

ITEM = {
    "title": "Detran-MG divulga orientações",
    "link": "https://Example.com/a/?utm_source=news",
    "source": "Example",
}


class SerpApiTests(SimpleTestCase):
    def test_redacts_the_api_key_and_maps_the_item(self):
        os.environ["SERPAPI_API_KEY"] = "secret-key"
        body = json.dumps(
            {
                "organic_results": [ITEM, {"title": "sem link"}],
                "search_metadata": {
                    "json_endpoint": "https://serpapi.com/searches/x.json?api_key=secret-key"
                },
            }
        ).encode()

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return body

        with patch("providers.serpapi.urlopen", return_value=Response()):
            outcome = fetch("Detran-MG", date(2026, 11, 25), date(2026, 12, 3))
        stored = json.dumps(outcome)
        self.assertNotIn("secret-key", stored)
        self.assertEqual(outcome["parameters"][0]["hl"], "pt-br")
        self.assertNotIn("num", outcome["parameters"][0])
        self.assertEqual(outcome["parameters"][0]["gl"], "br")
        self.assertIn("cd_min:11/25/2026", outcome["parameters"][0]["tbs"])
        self.assertIn("cd_max:12/03/2026", outcome["parameters"][0]["tbs"])
        self.assertEqual(outcome["pages"][0]["organic_results"][0], ITEM)
        self.assertEqual(outcome["result_count"], 2)
        self.assertEqual(
            outcome["items"],
            [
                {
                    "title": ITEM["title"],
                    "source": ITEM["source"],
                    "link": ITEM["link"],
                    "raw": ITEM,
                }
            ],
        )

    def test_keeps_the_first_page_when_the_next_one_is_empty(self):
        os.environ["SERPAPI_API_KEY"] = "secret-key"
        first = json.dumps(
            {
                "organic_results": [ITEM],
                "serpapi_pagination": {"next": "https://serpapi.com/search.json?start=10"},
            }
        ).encode()
        second = json.dumps(
            {"error": "Google hasn't returned any results for this query."}
        ).encode()
        bodies = [first, second]

        class Response:
            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self):
                return self.body

        with patch(
            "providers.serpapi.urlopen", side_effect=lambda url, timeout: Response(bodies.pop(0))
        ):
            outcome = fetch("Detran-MG", date(2026, 11, 26), date(2026, 12, 3))
        self.assertEqual(len(outcome["pages"]), 1)
        self.assertEqual(outcome["items"][0]["link"], ITEM["link"])
        self.assertEqual(outcome["parameters"][1]["start"], 10)
