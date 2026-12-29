import unittest

from nexus.core.budget import CumulativeBudget
from nexus.core.models import RetrievalBudget, RetrievalRequest
from nexus.evaluation.semantic_review import evaluate_review_report
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.process.internal_retrieval import ObligationQuery
from nexus.process.literal_reviewer import LiteralRequirementReviewer
from nexus.process.semantic_review import Verdict, review_internal_obligations
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot
from tests.unit.test_internal_procedural_retrieval import record


class LiteralReviewerTests(unittest.TestCase):
    def test_reviewer_integrates_with_verified_retrieval_and_is_evaluated(self):
        snapshot = ImmutableSnapshot("t", (record("a", "Conta requer aprovação.", "public"),))
        authority = MemoryEvidenceAuthority(snapshot)
        authority.grant("t", "alice", "public")
        authority.set_scope("t", "a", "public")
        session = authority.issue_session("t", "alice", "host")
        limits = RetrievalBudget(0, 100, 2, 20, 10000, 20)
        request = RetrievalRequest("Conta", limits, snapshot_id=snapshot.snapshot_id)
        obligations = (ObligationQuery("exact", "Conta requer aprovação.", "Conta"),
                       ObligationQuery("paraphrase", "Conta exige aprovação.", "Conta"),
                       ObligationQuery("negative", "Conta não requer aprovação.", "Conta"))
        bundle = retrieve_internal_bundle(authority, session, request, obligations=obligations)
        report = review_internal_obligations(authority, session, bundle, reviewer=LiteralRequirementReviewer(),
                                             budget=CumulativeBudget(limits), as_of=None)
        self.assertEqual([item.decision.verdict for item in report.findings],
                         [Verdict.SUPPORTS, Verdict.UNCERTAIN, Verdict.UNCERTAIN])
        # Synthetic labels intentionally include a paraphrase and contradiction;
        # this checks abstention accounting, not general reviewer quality.
        gold = {"exact": Verdict.SUPPORTS, "paraphrase": Verdict.SUPPORTS, "negative": Verdict.CONTRADICTS}
        evaluation = evaluate_review_report(report, gold)
        self.assertEqual(evaluation["reviewed"], 3)
        self.assertEqual(evaluation["support_predictions"], 1)
        self.assertEqual(evaluation["support_precision"], 1.0)
        self.assertEqual(evaluation["confusion_matrix"]["supports"]["uncertain"], 1)
        self.assertEqual(evaluation["confusion_matrix"]["contradicts"]["uncertain"], 1)

    def test_condition_and_multiple_sentences_are_not_confirmed(self):
        from nexus.ingestion.text import parse_utf8
        from nexus.security.transactional import InternalEvidence
        reviewer = LiteralRequirementReviewer()
        for text in ("Se aprovado, Conta requer licença.", "Conta requer licença. Caso urgente, não."):
            parsed = parse_utf8(text.encode(), revision_id="r")
            evidence = InternalEvidence(parsed.chunks[0].evidence, text)
            self.assertEqual(reviewer.assess("Conta requer licença.", (evidence,)).verdict, Verdict.UNCERTAIN)

    def test_mixed_evidence_abstains(self):
        from nexus.ingestion.text import parse_utf8
        from nexus.security.transactional import InternalEvidence
        excerpts = []
        for revision, text in (("a", "Conta requer licença."), ("b", "Conta não requer licença.")):
            parsed = parse_utf8(text.encode(), revision_id=revision)
            excerpts.append(InternalEvidence(parsed.chunks[0].evidence, text))
        self.assertEqual(LiteralRequirementReviewer().assess("Conta requer licença.", tuple(excerpts)).verdict,
                         Verdict.UNCERTAIN)


if __name__ == "__main__":
    unittest.main()
