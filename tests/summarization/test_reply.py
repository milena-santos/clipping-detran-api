import json

from django.test import SimpleTestCase

from llm.errors import CompletionError
from summarization.reply import summary_text


class ReplyTests(SimpleTestCase):
    def test_reads_the_summary_field(self):
        self.assertEqual(
            summary_text(json.dumps({"summary": "  O Detran informou.  "})), "O Detran informou."
        )

    def test_keeps_an_empty_summary(self):
        self.assertEqual(summary_text(json.dumps({"summary": "   "})), "")

    def test_rejects_text_outside_the_object(self):
        with self.assertRaises(CompletionError) as caught:
            summary_text("Desculpe, preciso do texto da matéria.")
        self.assertEqual(str(caught.exception), "The model did not return a summary.")

    def test_rejects_a_missing_field(self):
        with self.assertRaises(CompletionError) as caught:
            summary_text(json.dumps({"text": "O Detran informou."}))
        self.assertEqual(str(caught.exception), "The model did not return a summary.")
