import unittest

from nexus.ai.diagnostics import audit_lexical
from nexus.ai.retrieval import LexicalIndex
from nexus.ingestion.text import parse_utf8


class RetrievalDiagnosticTests(unittest.TestCase):
    def test_rank_cutoff_zero_score_and_recorded_citations(self):
        docs = [parse_utf8(text.encode(), revision_id=str(i)) for i, text in enumerate(
            ["approval approval", "approval", "case ZX-371 status HELD_DELIVERY"])]
        index = LexicalIndex.build(docs)
        hits = index.search("approval", strategy="lexical", limit=1)
        selected = hits[0].evidence.evidence_id
        trace = audit_lexical(index, "approval", limit=1, supplied_ids=[selected], cited_ids=[selected])
        self.assertEqual(trace["indexed_chunks"], 3)
        self.assertEqual(trace["chunks"][0]["evidence"]["evidence_id"], selected)
        self.assertAlmostEqual(trace["chunks"][0]["score"], hits[0].score)
        self.assertTrue(trace["chunks"][0]["cited_in_valid_claim"])
        self.assertEqual(trace["chunks"][1]["selection"], "below_limit")
        self.assertEqual(trace["chunks"][2]["selection"], "no_term_match")
        self.assertIsNone(trace["chunks"][2]["rank"])
        self.assertEqual(index.search("HELD_DELIVERY", strategy="lexical")[0].evidence,
                         docs[2].chunks[0].evidence)

    def test_rejects_unrecorded_citation_and_unknown_context(self):
        index = LexicalIndex.build([parse_utf8(b"alpha", revision_id="a")])
        with self.assertRaises(ValueError):
            audit_lexical(index, "alpha", cited_ids=["unknown"])
        with self.assertRaises(ValueError):
            audit_lexical(index, "alpha", supplied_ids=["unknown"])


if __name__ == "__main__":
    unittest.main()
