"""Smoke tests use declared synthetic texts, never production data."""
import unittest

from nexus.evaluation.evidence import evaluate
from nexus.evaluation.local_predictions import predict
from nexus.local_lab import LocalLab


class LocalPredictionsTests(unittest.TestCase):
    def setUp(self):
        self.corpus = {"documents": [{"name": "a.txt", "text": "alpha requer registro."},
                                     {"name": "b.txt", "text": "registro requer vistoria."},
                                     {"name": "c.txt", "text": "transporte requer seguro."}]}
        self.queries = {"queries": [{"query_id": "q1", "query": "alpha"},
                                    {"query_id": "q2", "query": "inexistente"}]}

    def test_predictions_are_deterministic_and_compatible_with_existing_scorer(self):
        baseline = predict(self.corpus, self.queries, strategy="bm25", limit=5)
        atlas = predict(self.corpus, self.queries, strategy="atlas", limit=5)
        self.assertEqual(atlas, predict(self.corpus, self.queries, strategy="atlas", limit=5))
        self.assertEqual([len(row["evidence_ids"]) for row in baseline["queries"]], [1, 0])
        self.assertEqual([len(row["evidence_ids"]) for row in atlas["queries"]], [2, 0])
        # Gold is defined independently from source chunks, not from predictions.
        lab = LocalLab()
        for document in self.corpus["documents"]:
            lab.add(document["name"], document["text"])
        gold = {"q1": frozenset(doc.parsed.chunks[0].evidence.evidence_id for doc in lab._documents[:2]),
                "q2": frozenset()}
        predicted = {r["query_id"]: frozenset(r["evidence_ids"]) for r in atlas["queries"]}
        report = evaluate(predicted, gold)
        self.assertEqual(report["queries"][0]["tp"], 2)

    def test_rejects_invalid_inputs_and_respects_result_cap(self):
        for strategy, limit in (("unknown", 5), ("atlas", True), ("bm25", 0), ("bm25", 21)):
            with self.assertRaises(ValueError):
                predict(self.corpus, self.queries, strategy=strategy, limit=limit)
        bad = {"queries": [{"query_id": "x", "query": "alpha"}, {"query_id": "x", "query": "alpha"}]}
        with self.assertRaises(ValueError):
            predict(self.corpus, bad, strategy="bm25")
        limited = predict(self.corpus, self.queries, strategy="atlas", limit=1)
        self.assertTrue(all(len(row["evidence_ids"]) <= 1 for row in limited["queries"]))


if __name__ == "__main__":
    unittest.main()
