import unittest
from unittest.mock import patch

from nexus.core.models import BundleStatus, ObligationStatus, RetrievalBudget, RetrievalRequest
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.process.internal_retrieval import ObligationQuery
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot
from tests.unit.test_internal_procedural_retrieval import record


class InternalObligationTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (
            record("a", "Conta requer aprovação.", "public"),
            record("b", "Crachá exige biometria.", "public"),
            record("c", "MFA requer segredo.", "secret"),
        ))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        for name, scope in (("a", "public"), ("b", "public"), ("c", "secret")):
            self.authority.set_scope("t", name, scope)
        self.session = self.authority.issue_session("t", "alice", "host")

    def retrieve(self, budget=100, obligations=None):
        items = obligations if obligations is not None else (ObligationQuery("badge", "Regra de crachá", "biometria"),
                                                              ObligationQuery("mfa", "Regra de MFA", "segredo"))
        request = RetrievalRequest("Conta", RetrievalBudget(0, budget, 2, 20, 10000, 20),
                                   snapshot_id=self.snapshot.snapshot_id)
        return retrieve_internal_bundle(self.authority, self.session, request, obligations=items)

    def test_targeted_search_adds_authorized_evidence_without_claiming_support(self):
        bundle = self.retrieve()
        by_id = {span.evidence_id: span.document_revision_id for span in bundle.evidence}
        obligations = {o.obligation_id: o for o in bundle.obligations}
        self.assertEqual(obligations["badge"].status, ObligationStatus.UNKNOWN)
        self.assertEqual({by_id[eid] for eid in obligations["badge"].evidence_ids}, {"b"})
        self.assertEqual(obligations["mfa"].evidence_ids, ())
        self.assertNotIn("c", by_id.values())
        self.assertEqual(bundle.status, BundleStatus.PARTIAL)
        self.assertEqual({gap.obligation_id for gap in bundle.missing_information if gap.obligation_id}, {"badge", "mfa"})

    def test_exhaustion_preserves_completed_target_and_marks_rest(self):
        bundle = self.retrieve(budget=4)
        self.assertEqual(bundle.trace.stop_reason, "budget_exhausted")
        obligations = {o.obligation_id: o for o in bundle.obligations}
        self.assertTrue(obligations["badge"].evidence_ids)
        self.assertFalse(obligations["mfa"].evidence_ids)
        self.assertTrue(any(g.obligation_id == "mfa" and "did not complete" in g.description for g in bundle.missing_information))

    def test_duplicate_obligations_and_revocation_are_rejected(self):
        item = ObligationQuery("id", "desc", "query")
        with self.assertRaises(ValueError):
            self.retrieve(obligations=(item, item))
        original = self.authority.search_internal
        calls = [0]
        def revoke(*args, **kwargs):
            result = original(*args, **kwargs)
            calls[0] += 1
            if calls[0] == 2:
                self.authority.revoke("t", "alice", "public")
            return result
        with patch.object(self.authority, "search_internal", side_effect=revoke):
            with self.assertRaises(PermissionError):
                self.retrieve()


if __name__ == "__main__":
    unittest.main()
