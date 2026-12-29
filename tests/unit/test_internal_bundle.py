import unittest
from unittest.mock import patch

from nexus.core.models import BundleStatus, ClaimStatus, RelationType, RetrievalBudget, RetrievalRequest
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot
from tests.unit.test_internal_procedural_retrieval import record


class InternalBundleTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (record("a", "Conta requer aprovação.", "public"),
                                                record("b", "aprovação requer vínculo.", "public"),
                                                record("c", "vínculo requer segredo.", "secret")))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        for name, scope in (("a", "public"), ("b", "public"), ("c", "secret")):
            self.authority.set_scope("t", name, scope)
        self.session = self.authority.issue_session("t", "alice", "host")

    def request(self, query="Conta", candidates=100, as_of=None):
        budget = RetrievalBudget(0, candidates, 3, 20, 10000, 20)
        return RetrievalRequest(query, budget, as_of=as_of, snapshot_id=self.snapshot.snapshot_id)

    def test_bundle_has_supported_candidates_without_restricted_sources(self):
        bundle = retrieve_internal_bundle(self.authority, self.session, self.request())
        self.assertEqual(bundle.status, BundleStatus.PARTIAL)
        self.assertEqual({s.document_revision_id for s in bundle.evidence}, {"a", "b"})
        process, = bundle.process_candidates
        labels = {step.step_id: step.action for step in process.steps}
        self.assertEqual({(labels[r.source_id], labels[r.target_id]) for r in process.relations},
                         {("Conta", "aprovação"), ("aprovação", "vínculo")})
        available = {span.evidence_id for span in bundle.evidence}
        for relation in process.relations:
            self.assertEqual(relation.status, ClaimStatus.CANDIDATE)
            self.assertEqual(relation.relation_type, RelationType.REQUIRES)
            self.assertTrue(set(relation.support[0].evidence_ids) <= available)
        self.assertTrue(bundle.missing_information)

    def test_missing_and_budget_exhaustion_are_distinct(self):
        missing = retrieve_internal_bundle(self.authority, self.session, self.request("inexistente"))
        self.assertEqual(missing.status, BundleStatus.NOT_FOUND)
        partial = retrieve_internal_bundle(self.authority, self.session, self.request(candidates=2))
        self.assertEqual(partial.status, BundleStatus.PARTIAL)
        self.assertEqual(partial.trace.stop_reason, "budget_exhausted")
        self.assertEqual({span.document_revision_id for span in partial.evidence}, {"a"})
        self.assertEqual(partial.process_candidates, ())

    def test_rejects_revoked_session(self):
        self.authority.revoke("t", "alice", "public")
        with self.assertRaises(PermissionError):
            retrieve_internal_bundle(self.authority, self.session, self.request())

    def test_revocation_during_assembly_discards_bundle(self):
        from nexus.process import internal_bundle
        original = internal_bundle._identifier
        def revoke(*args):
            result = original(*args)
            self.authority.revoke("t", "alice", "public")
            return result
        with patch.object(internal_bundle, "_identifier", side_effect=revoke):
            with self.assertRaises(PermissionError):
                retrieve_internal_bundle(self.authority, self.session, self.request())


if __name__ == "__main__":
    unittest.main()
