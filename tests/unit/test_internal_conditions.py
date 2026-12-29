from dataclasses import replace
from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from nexus.core.models import ConditionalCandidate, RetrievalBudget, RetrievalRequest
from nexus.process.conditional_extraction import extract_conditional_requirements
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord
from tests.unit.test_internal_procedural_retrieval import record


class InternalConditionTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (
            record("a", "Se aprovado, envio requer autorização.", "public"),
            record("b", "envio requer identidade ou passaporte.", "public"),
            record("c", "Se sigiloso, envio requer segredo.", "secret"),
        ))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        for name, scope in (("a", "public"), ("b", "public"), ("c", "secret")):
            self.authority.set_scope("t", name, scope)
        self.session = self.authority.issue_session("t", "alice", "host")

    def retrieve(self, candidates=100):
        request = RetrievalRequest("envio", RetrievalBudget(0, candidates, 2, 20, 10000, 20),
                                   snapshot_id=self.snapshot.snapshot_id)
        return retrieve_internal_bundle(self.authority, self.session, request)

    def test_guards_and_alternatives_are_candidates_with_evidence(self):
        bundle = self.retrieve()
        self.assertEqual(bundle.schema_version, "1.1")
        self.assertEqual({(c.guard_marker, c.guard_text, c.prerequisites) for c in bundle.conditional_candidates},
                         {("se", "aprovado", ("autorização",)), (None, None, ("identidade", "passaporte"))})
        available = {span.evidence_id: span.document_revision_id for span in bundle.evidence}
        self.assertEqual({available[c.evidence_id] for c in bundle.conditional_candidates}, {"a", "b"})
        self.assertNotIn("c", available.values())
        self.assertEqual(bundle.process_candidates, ())

    def test_budget_exhaustion_discards_partial_extraction(self):
        bundle = self.retrieve(candidates=4)
        self.assertEqual(bundle.trace.stop_reason, "budget_exhausted")
        self.assertEqual(bundle.conditional_candidates, ())
        self.assertIn("Conditional extraction not completed.", bundle.trace.events)

    def test_revocation_during_extraction_discards_bundle(self):
        def revoke(*args, **kwargs):
            result = extract_conditional_requirements(*args, **kwargs)
            self.authority.revoke("t", "alice", "public")
            return result
        with patch("nexus.security.transactional.extract_conditional_requirements", side_effect=revoke):
            with self.assertRaises(PermissionError):
                self.retrieve()

    def test_candidates_need_evidence_and_version(self):
        bundle = self.retrieve()
        with self.assertRaises(ValueError):
            replace(bundle, evidence=())
        with self.assertRaises(ValueError):
            replace(bundle, schema_version="1.0")
        with self.assertRaises(ValueError):
            ConditionalCandidate("id", "a", ("x",), None, None, "e")

    def test_expired_conditional_not_returned(self):
        first = self.snapshot.records[0]
        old = SnapshotRecord(replace(first.revision, effective_from=datetime(2020, 1, 1, tzinfo=timezone.utc),
                                     effective_to=datetime(2021, 1, 1, tzinfo=timezone.utc)), first.text)
        snapshot = ImmutableSnapshot("t", (old,))
        authority = MemoryEvidenceAuthority(snapshot)
        authority.grant("t", "alice", "public")
        authority.set_scope("t", "a", "public")
        session = authority.issue_session("t", "alice", "host")
        request = RetrievalRequest("envio", RetrievalBudget(0, 100, 2, 20, 10000, 20),
                                   as_of=datetime(2022, 1, 1, tzinfo=timezone.utc), snapshot_id=snapshot.snapshot_id)
        bundle = retrieve_internal_bundle(authority, session, request)
        self.assertEqual(bundle.conditional_candidates, ())
        self.assertEqual(bundle.evidence, ())


if __name__ == "__main__":
    unittest.main()
