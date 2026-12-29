from dataclasses import replace
import unittest

from nexus.core.budget import CumulativeBudget
from nexus.core.models import ObligationStatus, RetrievalBudget, RetrievalRequest
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.process.internal_retrieval import ObligationQuery
from nexus.process.semantic_review import ReviewerDecision, Verdict, review_internal_obligations
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot
from tests.unit.test_internal_procedural_retrieval import record


class InternalSemanticReviewTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (record("a", "Conta requer aprovação.", "public"),
                                                record("b", "Conta requer segredo.", "secret")))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        self.authority.set_scope("t", "a", "public")
        self.authority.set_scope("t", "b", "secret")
        self.session = self.authority.issue_session("t", "alice", "host")
        limits = RetrievalBudget(0, 100, 2, 20, 10000, 20)
        self.request = RetrievalRequest("Conta", limits, snapshot_id=self.snapshot.snapshot_id)
        self.bundle = retrieve_internal_bundle(self.authority, self.session, self.request,
                                               obligations=(ObligationQuery("approval", "Aprovação é necessária", "aprovação"),
                                                            ObligationQuery("missing", "Regra MFA", "MFA")))

    def review(self, reviewer, candidates=100):
        budget = CumulativeBudget(RetrievalBudget(0, candidates, 2, 20, 10000, 20))
        return review_internal_obligations(self.authority, self.session, self.bundle,
                                          reviewer=reviewer, budget=budget, as_of=None)

    def test_reviewer_receives_only_authorized_verified_text_and_bundle_stays_unknown(self):
        class Reviewer:
            def assess(self, obligation, evidence):
                assert obligation == "Aprovação é necessária"
                assert [item.quote for item in evidence] == ["Conta requer aprovação."]
                return ReviewerDecision(Verdict.SUPPORTS, (evidence[0].span.evidence_id,), "Afirmação explícita.")
        report = self.review(Reviewer())
        self.assertEqual([finding.status for finding in report.findings], ["reviewed", "no_evidence"])
        self.assertEqual(report.findings[0].decision.verdict, Verdict.SUPPORTS)
        self.assertEqual(self.bundle.obligations[0].status, ObligationStatus.UNKNOWN)

    def test_unknown_evidence_and_callback_failure_cannot_become_support(self):
        class Bad:
            def assess(self, obligation, evidence):
                return ReviewerDecision(Verdict.SUPPORTS, ("unknown",), "Inventado")
        self.assertEqual(self.review(Bad()).findings[0].status, "review_failed")
        class Broken:
            def assess(self, obligation, evidence):
                raise RuntimeError("do not disclose error")
        self.assertEqual(self.review(Broken()).findings[0].status, "review_failed")

    def test_revocation_and_budget_exhaustion(self):
        authority = self.authority
        class Revoke:
            def assess(self, obligation, evidence):
                authority.revoke("t", "alice", "public")
                return ReviewerDecision(Verdict.UNCERTAIN, (), "Sem conclusão")
        self.assertEqual(self.review(Revoke(), candidates=0).stop_reason, "budget_exhausted")
        with self.assertRaises(PermissionError):
            self.review(Revoke())

    def test_tampered_span_and_restricted_evidence_denied(self):
        span = self.bundle.evidence[0]
        with self.assertRaises(ValueError):
            self.authority.read_evidence_internal(self.session, (replace(span, quote_sha256="0" * 64),),
                                                  snapshot_id=self.snapshot.snapshot_id)
        from nexus.ingestion.text import parse_utf8
        secret = parse_utf8("Conta requer segredo.".encode(), revision_id="b").chunks[0].evidence
        with self.assertRaises(PermissionError):
            self.authority.read_evidence_internal(self.session, (secret,), snapshot_id=self.snapshot.snapshot_id)


if __name__ == "__main__":
    unittest.main()
