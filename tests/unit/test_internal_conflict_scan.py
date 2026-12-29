import unittest
from unittest.mock import patch

from nexus.core.models import RetrievalBudget, RetrievalRequest
from nexus.process.conflicts import detect_literal_conflicts
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot
from tests.unit.test_internal_procedural_retrieval import record


class InternalConflictScanTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (
            record("a", "Acesso requer aprovação.", "public"),
            record("b", "Acesso não requer aprovação.", "public"),
            record("c", "Acesso não requer aprovação.", "secret"),
            record("d", "Compra requer orçamento.", "public"),
            record("e", "Compra não requer orçamento.", "public"),
        ))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        for name, scope in (("a", "public"), ("b", "public"), ("c", "secret"),
                            ("d", "public"), ("e", "public")):
            self.authority.set_scope("t", name, scope)
        self.session = self.authority.issue_session("t", "alice", "host")
        self.request = RetrievalRequest("Acesso", RetrievalBudget(0, 100, 2, 20, 10000, 20),
                                        snapshot_id=self.snapshot.snapshot_id)

    def test_only_relevant_authorized_conflict_has_both_spans(self):
        with patch("nexus.security.transactional.detect_literal_conflicts", wraps=detect_literal_conflicts) as scanner:
            bundle = retrieve_internal_bundle(self.authority, self.session, self.request)
        self.assertEqual({doc.revision_id for doc in scanner.call_args.args[0]}, {"a", "b", "d", "e"})
        self.assertEqual(len(bundle.conflicts), 1)
        by_id = {span.evidence_id: span.document_revision_id for span in bundle.evidence}
        self.assertEqual({by_id[eid] for eid in bundle.conflicts[0].evidence_ids}, {"a", "b"})
        self.assertNotIn("c", by_id.values())
        self.assertIn("Candidate literal disagreement", bundle.conflicts[0].description)

    def test_revocation_during_scan_discards_result(self):
        def revoke(*args, **kwargs):
            result = detect_literal_conflicts(*args, **kwargs)
            self.authority.revoke("t", "alice", "public")
            return result
        with patch("nexus.security.transactional.detect_literal_conflicts", side_effect=revoke):
            with self.assertRaises(PermissionError):
                retrieve_internal_bundle(self.authority, self.session, self.request)

    def test_budget_exhaustion_preserves_completed_search_and_graph(self):
        request = RetrievalRequest("Acesso", RetrievalBudget(0, 6, 2, 20, 10000, 20),
                                   snapshot_id=self.snapshot.snapshot_id)
        result = retrieve_internal_bundle(self.authority, self.session, request)
        self.assertEqual(result.trace.stop_reason, "budget_exhausted")
        self.assertTrue(result.process_candidates)
        self.assertEqual(result.conflicts, ())
        self.assertIn("Literal conflict scan not completed.", result.trace.events)


if __name__ == "__main__":
    unittest.main()
