from django.test import TestCase

from collection.models import SearchResult, SearchRun, SearchSubject
from summarization.models import ArticleText
from tests.api import authenticated_client
from tests.articles.test_views import article
from tests.collection.fixtures import search_query


class ArticleMentionTests(TestCase):
    def setUp(self):
        self.client, _, _ = authenticated_client()
        self.detran = SearchSubject.objects.create(
            name="Detran Minas Gerais", context="Minas Gerais"
        )
        self.banana = SearchSubject.objects.create(name="Banana")
        self.detran_query = search_query("Detran MG", self.detran)
        self.banana_query = search_query("banana", self.banana)
        search_query("Detran mineiro", self.detran)
        search_query("bananas", self.banana)

    def link(self, item, query):
        discovered = item.first_discovered_at
        run = SearchRun.objects.create(
            query=query, started_at=discovered, window_start=discovered, window_end=discovered
        )
        SearchResult.objects.create(search_run=run, article=item, position=1, raw_item={})

    def create_article(self, slug, title, body=None, status=ArticleText.Status.EXTRACTED):
        url = f"https://example.com/{slug}"
        item = article(title=title, url=url, canonical_url=url)
        if body is not None:
            ArticleText.objects.create(article=item, body=body, status=status)
        return item

    def list_rows(self, subject, status="all"):
        response = self.client.get(
            "/api/v1/articles/",
            {"subject_id": str(subject.pk), "mention_status": status, "page_size": 2},
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_same_article_can_have_different_states_per_subject(self):
        item = self.create_article(
            "shared", "Calendário", "O Detran mineiro divulgou o calendário."
        )
        self.link(item, self.detran_query)
        self.link(item, self.banana_query)
        self.assertEqual(self.list_rows(self.detran)["results"][0]["mention_status"], "matched")
        self.assertEqual(
            self.list_rows(self.detran)["results"][0]["mention_evidence"],
            {"text": "Detran mineiro", "location": "body"},
        )
        self.assertEqual(self.list_rows(self.banana)["results"][0]["mention_status"], "not_matched")
        self.assertEqual(self.list_rows(self.banana, "matched")["count"], 0)

    def test_broad_search_term_does_not_confirm_a_mention_in_another_state(self):
        response = self.client.post(
            "/api/v1/search-queries/",
            {"subject": str(self.detran.pk), "term": "Detran"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        broad = self.detran.queries.get(term="Detran")
        self.assertFalse(broad.verify_mention)
        sp = self.create_article(
            "detran-sp", "Detran-SP anuncia calendário", "O Detran de São Paulo divulgou as datas."
        )
        mg = self.create_article("detran-mg", "Detran/MG anuncia calendário")
        self.link(sp, broad)
        self.link(mg, broad)

        matched = self.list_rows(self.detran, "matched")["results"][0]
        unmatched = self.list_rows(self.detran, "not_matched")["results"][0]
        self.assertEqual(matched["id"], str(mg.pk))
        self.assertEqual(matched["mention_evidence"], {"text": "Detran/MG", "location": "title"})
        self.assertEqual(unmatched["id"], str(sp.pk))
        self.assertIsNone(unmatched["mention_evidence"])
        self.assertTrue(broad.active)

    def test_does_not_join_fragments_across_a_sentence_or_other_words(self):
        item = self.create_article(
            "separate",
            "Detran. MG ficará de fora.",
            "O Detran de São Paulo recebe motoristas de MG.",
        )
        self.link(item, self.detran_query)

        result = self.list_rows(self.detran, "not_matched")["results"][0]
        self.assertEqual(result["id"], str(item.pk))
        self.assertIsNone(result["mention_evidence"])

    def test_subject_without_verification_terms_stays_unverified(self):
        subject = SearchSubject.objects.create(name="Mobilidade")
        broad = search_query("Mobilidade", subject, verify_mention=False)
        item = self.create_article("transport", "Mobilidade", "Discussões sobre mobilidade.")
        self.link(item, broad)

        self.assertEqual(self.list_rows(subject, "unverified")["count"], 1)

    def test_matches_only_approved_terms_and_keeps_history(self):
        matched = self.create_article("banana", "Bananas maduras")
        other = self.create_article("other", "Bananinha", "Produto de bananais.")
        unrelated = self.create_article("unrelated", "Detran/MG anuncia mudanças")
        unavailable = self.create_article(
            "unknown", "Relato", "Banana", ArticleText.Status.UNAVAILABLE
        )
        self.link(matched, self.banana_query)
        self.link(other, self.banana_query)
        self.link(unavailable, self.banana_query)
        self.link(unrelated, self.detran_query)

        self.banana_query.active = False
        self.banana_query.save(update_fields=["active"])
        self.assertEqual(self.list_rows(self.banana)["count"], 3)
        for state, item in (
            ("matched", matched),
            ("not_matched", other),
            ("unverified", unavailable),
        ):
            result = self.list_rows(self.banana, state)
            self.assertEqual(result["count"], 1)
            self.assertEqual(result["results"][0]["id"], str(item.pk))
        self.assertEqual(self.list_rows(self.detran, "matched")["count"], 1)

    def test_classification_updates_after_extraction(self):
        item = self.create_article("unread", "Receita simples")
        self.link(item, self.banana_query)
        self.assertEqual(self.list_rows(self.banana, "unverified")["count"], 1)
        ArticleText.objects.create(
            article=item, status=ArticleText.Status.EXTRACTED, body="Use banana."
        )
        self.assertEqual(self.list_rows(self.banana, "matched")["count"], 1)

    def test_rejects_unknown_filter_values(self):
        for parameter in ("mention_status", "subject_id"):
            response = self.client.get("/api/v1/articles/", {parameter: "unknown"})
            self.assertEqual(response.status_code, 400)
