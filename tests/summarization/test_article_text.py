from django.db import IntegrityError, transaction
from django.test import TestCase

from summarization.models import ArticleText
from tests.summarization.fixtures import article


class ArticleTextTests(TestCase):
    def test_stores_one_text_for_an_article(self):
        created = article(
            title="Detran-MG divulga novas orientações",
            source_name="Veículo de exemplo",
        )
        text = ArticleText.objects.create(article=created, status=ArticleText.Status.PENDING)
        self.assertEqual(created.text.id, text.id)
        self.assertEqual(text.body, "")
        self.assertIsNone(text.extracted_at)

    def test_rejects_a_second_text_for_the_same_article(self):
        created = article(
            title="Detran-MG divulga novas orientações",
            source_name="Veículo de exemplo",
        )
        ArticleText.objects.create(article=created, status=ArticleText.Status.PENDING)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ArticleText.objects.create(article=created, status=ArticleText.Status.EXTRACTED)
