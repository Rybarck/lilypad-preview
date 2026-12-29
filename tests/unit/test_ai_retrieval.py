"""Offline contract tests; the vectors below are test doubles, not AI results."""
import unittest
from dataclasses import replace

from nexus.ai.retrieval import SemanticIndex
from nexus.ingestion.text import parse_utf8


class EmbeddingDouble:
    def __init__(self, vectors):
        self.vectors = vectors
        self.calls = []

    def embed(self, texts):
        self.calls.append(texts)
        return [self.vectors[text] for text in texts]


class SemanticRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.docs = [parse_utf8(b"alpha requirement", revision_id="a"),
                     parse_utf8(b"beta record", revision_id="b")]
        self.provider = EmbeddingDouble({"alpha requirement": [1.0, 0.0],
                                         "beta record": [0.0, 1.0],
                                         "beta": [1.0, 0.0],
                                         "unrelated": [1.0, 0.0]})

    def test_dense_retrieval_and_hybrid_rrf_are_real_computation(self):
        index = SemanticIndex.build(self.docs, self.provider)
        dense = index.search("beta", self.provider, strategy="dense")
        hybrid = index.search("beta", self.provider, strategy="hybrid")
        self.assertEqual([h.evidence.document_revision_id for h in dense], ["a", "b"])
        self.assertEqual([h.evidence.document_revision_id for h in hybrid], ["b", "a"])
        self.assertAlmostEqual(hybrid[0].score, 1 / 62 + 1 / 61)
        self.assertEqual(hybrid[0].text, "beta record")
        self.assertEqual(hybrid[0].dense_score, 0.0)
        self.assertGreater(hybrid[0].lexical_score, 0)

    def test_dense_results_do_not_claim_relevance(self):
        index = SemanticIndex.build(self.docs, self.provider)
        hits = index.search("unrelated", self.provider, limit=1)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].evidence.document_revision_id, "a")

    def test_rejects_invalid_vectors_and_different_provider(self):
        for vectors in ([0, 0], [float("nan"), 1], [float("inf"), 1], [True, 1], []):
            provider = EmbeddingDouble({"alpha requirement": vectors, "beta record": [1, 0]})
            with self.subTest(vectors=vectors), self.assertRaises(ValueError):
                SemanticIndex.build(self.docs, provider)
        provider = EmbeddingDouble({"alpha requirement": [1, 0], "beta record": [1]})
        with self.assertRaises(ValueError):
            SemanticIndex.build(self.docs, provider)
        index = SemanticIndex.build(self.docs, self.provider)
        with self.assertRaises(ValueError):
            index.search("beta", EmbeddingDouble({"beta": [1, 0]}))
        self.provider.vectors["beta"] = [1]
        with self.assertRaises(ValueError):
            index.search("beta", self.provider)

    def test_invalid_source_cannot_be_embedded(self):
        document = self.docs[0]
        invalid_chunk = replace(document.chunks[0], text="forged")
        invalid = replace(document, chunks=(invalid_chunk,))
        with self.assertRaises(ValueError):
            SemanticIndex.build([invalid], self.provider)
        self.assertEqual(self.provider.calls, [])
        with self.assertRaises(ValueError):
            SemanticIndex.build([document, document], self.provider)
        self.assertEqual(self.provider.calls, [])

    def test_empty_corpus_and_input_validation(self):
        index = SemanticIndex.build([], self.provider)
        self.assertEqual(index.search("beta", self.provider), ())
        self.assertEqual(self.provider.calls, [])
        for query, strategy, limit in (("", "dense", 1), ("beta", "other", 1), ("beta", "dense", True)):
            with self.assertRaises(ValueError):
                index.search(query, self.provider, strategy=strategy, limit=limit)

    def test_embedding_batches_are_bounded_and_ordered(self):
        text = "".join(f"line{i:02}\n" for i in range(40))
        doc = parse_utf8(text.encode(), revision_id="many", max_chunk_chars=7)
        self.assertEqual(len(doc.chunks), 40)
        provider = EmbeddingDouble({chunk.text: [1, 2] for chunk in doc.chunks})
        SemanticIndex.build([doc], provider)
        self.assertEqual([len(call) for call in provider.calls], [32, 8])
        self.assertEqual([text for call in provider.calls for text in call], [chunk.text for chunk in doc.chunks])


if __name__ == "__main__":
    unittest.main()
