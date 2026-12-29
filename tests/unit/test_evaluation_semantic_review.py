import unittest

from nexus.evaluation.semantic_review import evaluate_review_report
from nexus.process.semantic_review import InternalReviewReport, ReviewFinding, ReviewerDecision, Verdict


class ReviewEvaluationTests(unittest.TestCase):
    def test_confusion_matrix_separates_abstention_failure_and_missing(self):
        def decision(verdict):
            return ReviewerDecision(verdict, () if verdict is Verdict.UNCERTAIN else ("e",), "reason")
        report = InternalReviewReport((ReviewFinding("a", "reviewed", decision(Verdict.SUPPORTS)),
                                       ReviewFinding("b", "reviewed", decision(Verdict.SUPPORTS)),
                                       ReviewFinding("c", "reviewed", decision(Verdict.UNCERTAIN)),
                                       ReviewFinding("d", "review_failed")), "completed")
        gold = {"a": Verdict.SUPPORTS, "b": Verdict.CONTRADICTS, "c": Verdict.UNCERTAIN,
                "d": Verdict.SUPPORTS, "e": Verdict.SUPPORTS}
        result = evaluate_review_report(report, gold)
        self.assertEqual(result["support_precision"], 0.5)
        self.assertEqual(result["confusion_matrix"]["contradicts"]["supports"], 1)
        self.assertEqual(result["unreviewed"]["review_failed"], 1)
        self.assertEqual(result["unreviewed"]["missing"], 1)
        self.assertEqual(result["reviewed"], 3)

    def test_unknown_and_invalid_findings_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_review_report(InternalReviewReport((ReviewFinding("unknown", "no_evidence"),), "completed"), {})
        with self.assertRaises(ValueError):
            evaluate_review_report(InternalReviewReport((ReviewFinding("a", "reviewed"),), "completed"),
                                   {"a": Verdict.SUPPORTS})


if __name__ == "__main__":
    unittest.main()
