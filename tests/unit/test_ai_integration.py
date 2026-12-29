"""Offline integration test: fake provider, real ingestion/retrieval/validation."""
import json
import unittest

from nexus.ai.extraction import extract_candidates
from nexus.ai.pipeline import answer_question
from nexus.ai.retrieval import SemanticIndex
from nexus.ingestion.text import parse_utf8, verify_span


class FakeProvider:
    def embed(self, texts):
        return [[1.0, float("aprovação" in text.casefold())] for text in texts]

    def chat(self, messages, *, json_schema=None):
        if "entities" in json_schema["properties"]:
            return json.dumps({"entities": [{"id": "x", "name": "conta", "type": "system",
                                             "origin": "explicit", "quote": "Conta requer aprovação."}],
                               "relations": []})
        return json.dumps({"claims": [{"text": "A conta requer aprovação.", "sources": [0]}], "gaps": []})


class SemanticIntegrationTests(unittest.TestCase):
    def test_synthetic_corpus_through_extraction_index_and_answer(self):
        document = parse_utf8("Conta requer aprovação.".encode(), revision_id="synthetic")
        provider = FakeProvider()
        candidates = extract_candidates(document, provider)
        self.assertTrue(verify_span(document, candidates.entities[0].evidence))
        index = SemanticIndex.build([document], provider)
        answer = answer_question("Como obter conta?", index, provider, provider)
        self.assertEqual(answer.status, "partial")
        self.assertTrue(verify_span(document, answer.claims[0].evidence[0]))

    def test_changed_model_requires_reindexing(self):
        provider = FakeProvider()
        provider.embedding_model = "first"
        document = parse_utf8(b"Example text", revision_id="r")
        index = SemanticIndex.build([document], provider)
        provider.embedding_model = "other"
        with self.assertRaisesRegex(ValueError, "rebuild"):
            index.search("Example", provider)

    def test_whitespace_only_chunks_are_not_embedded(self):
        document = parse_utf8(b"\n" * 8, revision_id="r", max_chunk_chars=1)
        class NoCalls(FakeProvider):
            def embed(self, texts):
                raise AssertionError("whitespace should not be embedded")
        provider = NoCalls()
        index = SemanticIndex.build([document], provider)
        self.assertEqual(index.search("query", provider), ())


if __name__ == "__main__":
    unittest.main()
