import unittest

from nexus.core.models import (
    BundleStatus, EvidenceBundle, KnowledgeGap, Obligation, ObligationStatus,
    ProcessCandidate, RetrievalTrace,
)


def make_bundle(**changes):
    values = dict(query="q", snapshot_id="s", status=BundleStatus.PARTIAL,
                  process_candidates=(), evidence=(), obligations=(), conflicts=(),
                  missing_information=(), trace=RetrievalTrace("no_progress"))
    values.update(changes)
    return EvidenceBundle(**values)


class BundleIntegrityTests(unittest.TestCase):
    def test_rejects_duplicated_process_id_even_with_different_values(self):
        with self.assertRaisesRegex(ValueError, "duplicate process id"):
            make_bundle(process_candidates=(ProcessCandidate("p", "One"), ProcessCandidate("p", "Two")))

    def test_rejects_duplicated_obligation_id(self):
        with self.assertRaisesRegex(ValueError, "duplicate obligation id"):
            make_bundle(obligations=(Obligation("o", "First", ObligationStatus.UNKNOWN),
                                     Obligation("o", "Second", ObligationStatus.UNKNOWN)))

    def test_gap_may_point_only_to_present_obligation(self):
        with self.assertRaisesRegex(ValueError, "gap references obligation"):
            make_bundle(missing_information=(KnowledgeGap("missing", "absent"),))
        result = make_bundle(obligations=(Obligation("o", "Need evidence", ObligationStatus.UNKNOWN),),
                             missing_information=(KnowledgeGap("not found", "o"), KnowledgeGap("general")))
        self.assertEqual(len(result.missing_information), 2)


if __name__ == "__main__":
    unittest.main()
