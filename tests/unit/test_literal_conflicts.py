import unittest
from dataclasses import replace

from nexus.ingestion.text import parse_utf8, verify_span
from nexus.process.conflicts import detect_literal_conflicts


class LiteralConflictTests(unittest.TestCase):
    def test_opposed_sources_remain_candidates_with_both_evidence_spans(self):
        left = parse_utf8("Acesso requer aprovação.".encode(), revision_id="a")
        right = parse_utf8("Acesso não requer aprovação.".encode(), revision_id="b")
        result = detect_literal_conflicts((left, right))
        self.assertEqual(len(result.conflicts), 1)
        candidate = result.conflicts[0]
        self.assertEqual((candidate.action, candidate.prerequisite, candidate.status), ("Acesso", "aprovação", "candidate"))
        self.assertTrue(verify_span(left, candidate.positive))
        self.assertTrue(verify_span(right, candidate.negative))

    def test_conditions_alternatives_and_other_labels_do_not_create_conflicts(self):
        docs = (parse_utf8("Acesso requer aprovação.".encode(), revision_id="a"),
                parse_utf8("Se urgente, Acesso não requer aprovação.\nAcesso não requer aprovação ou registro.\nAcesso não exige aprovação.".encode(), revision_id="b"))
        self.assertEqual(detect_literal_conflicts(docs).conflicts, ())

    def test_limit_integrity_and_same_revision(self):
        first = parse_utf8("Acesso requer aprovação.\nAcesso não requer aprovação.".encode(), revision_id="a")
        self.assertEqual(detect_literal_conflicts((first,)).conflicts, ())
        second = parse_utf8("Acesso não requer aprovação.".encode(), revision_id="b")
        self.assertTrue(detect_literal_conflicts((first, second), max_sentences=1).truncated)
        with self.assertRaises(ValueError):
            detect_literal_conflicts((replace(first, text="alterado"),))
        with self.assertRaises(ValueError):
            detect_literal_conflicts((first, second), max_claims=True)


if __name__ == "__main__":
    unittest.main()
