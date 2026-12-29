import hashlib
import unittest
from unittest.mock import patch

from nexus.core.budget import CumulativeBudget
from nexus.core.documents import DocumentRevision
from nexus.core.models import RetrievalBudget
from nexus.process.internal_retrieval import explore_internal
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


def record(name, text, scope):
    return SnapshotRecord(DocumentRevision("t", name, name, "local://" + name,
                          hashlib.sha256(text.encode()).hexdigest(), scope), text)


class InternalProceduralTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (
            record("a", "Conta requer aprovação.", "public"),
            record("b", "aprovação requer vínculo.", "public"),
            record("c", "vínculo requer segredo.", "secret"),
        ))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        for name, scope in (("a", "public"), ("b", "public"), ("c", "secret")):
            self.authority.set_scope("t", name, scope)
        self.session = self.authority.issue_session("t", "alice", "host")

    def budget(self, candidates=100):
        return CumulativeBudget(RetrievalBudget(0, candidates, 3, 20, 10000, 20))

    def explore(self, budget, query="Conta"):
        return explore_internal(self.authority, self.session, query, snapshot_id=self.snapshot.snapshot_id,
                                budget=budget, max_hops=2)

    def test_search_expands_cross_document_without_restricted_bridge(self):
        result = self.explore(self.budget())
        self.assertEqual(result.stop_reason, "completed")
        self.assertEqual({edge.evidence.document_revision_id for edge in result.expansion.edges}, {"a", "b"})
        self.assertNotIn("segredo", {node.text for node in result.expansion.graph._nodes})

    def test_budget_preserves_only_completed_search(self):
        result = self.explore(self.budget(candidates=2))
        self.assertEqual(result.stop_reason, "budget_exhausted")
        self.assertEqual(len(result.hits), 1)
        self.assertIsNone(result.expansion)
        self.assertTrue(any("budget" in gap for gap in result.gaps))

    def test_no_match_and_revocation_between_stages(self):
        self.assertEqual(self.explore(self.budget(), "inexistente").stop_reason, "not_found")
        original = self.authority.search_internal
        def revoke_after_search(*args, **kwargs):
            hits = original(*args, **kwargs)
            self.authority.revoke("t", "alice", "public")
            return hits
        with patch.object(self.authority, "search_internal", side_effect=revoke_after_search):
            with self.assertRaises(PermissionError):
                self.explore(self.budget())


if __name__ == "__main__":
    unittest.main()
