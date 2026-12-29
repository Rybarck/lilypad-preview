"""Temporary attachments: deterministic checks with a fake embedding model."""
import hashlib
import unittest

from nexus.ai.retrieval import SearchHit
from nexus.conversation.attachments import TemporaryAttachmentIndex
from nexus.ingestion.text import parse_utf8


class FakeEmbeddingProvider:
    def __init__(self):
        self.calls = []
        self.embedding_model = "test-double"

    def embed(self, texts):
        self.calls.append(tuple(texts))
        return [[1.0, 0.5] for _ in texts]


class FakeBase:
    def __init__(self, hits=()):
        self.hits = hits
        self.calls = []

    def search(self, query, provider, *, strategy="hybrid", limit=5):
        self.calls.append((query, strategy, limit))
        return self.hits[:limit]


class AttachmentTests(unittest.TestCase):
    def test_lexical_attachment_search_needs_no_embeddings(self):
        class NoEmbedding:
            def embed(self, texts):
                raise AssertionError("unexpected embedding call")
        class EmptyIndex:
            def search(self, query, provider, *, strategy, limit):
                return ()
        provider = NoEmbedding()
        index = TemporaryAttachmentIndex(EmptyIndex(), provider,
                                         [{"name": "cv.txt", "text": "Experiência em análise de dados."}],
                                         lexical=True)
        self.assertTrue(index.search("análise dados", provider, strategy="lexical"))

    def setUp(self):
        self.provider = FakeEmbeddingProvider()
        self.base_document = parse_utf8("Base aprovada.".encode(), revision_id="base:1")
        chunk = self.base_document.chunks[0]
        self.base_hit = SearchHit(chunk.evidence, chunk.text, 0.2, 0.4, 0.1)
        self.base = FakeBase((self.base_hit,))

    def test_lazy_index_fuses_real_source_spans_without_mutating_base(self):
        index = TemporaryAttachmentIndex(self.base, self.provider,
                                         [{"name": "teste.txt", "text": "Solicitação requer revisão."}])
        self.assertEqual(self.provider.calls, [])
        self.assertEqual(self.base.calls, [])
        self.assertEqual(list(index.names.values()), ["teste.txt"])
        hits = index.search("solicitação", self.provider, strategy="hybrid", limit=5)
        self.assertEqual(len(hits), 2)
        self.assertEqual(self.base.calls, [("solicitação", "hybrid", 20)])
        self.assertEqual(self.base.hits, (self.base_hit,))
        temporary = next(hit for hit in hits if hit.evidence.document_revision_id in index.names)
        self.assertEqual(temporary.text, "Solicitação requer revisão.")
        self.assertEqual(hashlib.sha256(temporary.text.encode()).hexdigest(), temporary.evidence.quote_sha256)
        self.assertEqual((temporary.evidence.start, temporary.evidence.end), (0, len(temporary.text)))
        self.assertAlmostEqual(temporary.score, 1 / 61)
        self.assertEqual(len(self.provider.calls), 2)  # one batch and one query
        index.search("revisão", self.provider)
        self.assertEqual(len(self.provider.calls), 3)  # index reused within this turn

    def test_turns_use_distinct_revisions_and_no_attachment_delegates(self):
        attachments = [{"name": "teste.txt", "text": "Texto."}]
        first = TemporaryAttachmentIndex(self.base, self.provider, attachments)
        second = TemporaryAttachmentIndex(self.base, self.provider, attachments)
        self.assertNotEqual(tuple(first.names), tuple(second.names))
        empty = TemporaryAttachmentIndex(self.base, self.provider, [])
        self.assertEqual(empty.search("base", self.provider, limit=1), (self.base_hit,))
        self.assertEqual(self.provider.calls, [])

    def test_rejects_invalid_inputs_before_provider_calls(self):
        bad_values = [
            [{"name": "a", "text": "t"}] * 4,
            [{"name": "a", "text": "t"}, {"name": "a", "text": "x"}],
            [{"name": "../a", "text": "x"}],
            [{"name": "a\\b", "text": "x"}],
            [{"name": "x", "text": "\ud800"}],
            [{"name": "x", "text": "à" * 50_001}],
            [{"name": "x", "text": " "}],
            [{"name": "x", "text": "ok", "extra": 1}],
            [{"name": "x", "text": "x\n" * 600, "other": 0}],
        ]
        for value in bad_values:
            with self.subTest(value=str(value)[:50]), self.assertRaises(ValueError):
                TemporaryAttachmentIndex(self.base, self.provider, value)
        self.assertEqual(self.provider.calls, [])

    def test_search_validation_and_failed_base_do_not_transmit_attachment(self):
        class FailedBase(FakeBase):
            def search(self, *args, **kwargs):
                raise PermissionError("access denied")
        index = TemporaryAttachmentIndex(FailedBase(), self.provider, [{"name": "a", "text": "privado"}])
        for query, provider, kwargs in (("", self.provider, {}), ("ok", object(), {}),
                                        ("ok", self.provider, {"limit": True})):
            with self.assertRaises(ValueError):
                index.search(query, provider, **kwargs)
        with self.assertRaises(PermissionError):
            index.search("ok", self.provider)
        self.assertEqual(self.provider.calls, [])


if __name__ == "__main__":
    unittest.main()
