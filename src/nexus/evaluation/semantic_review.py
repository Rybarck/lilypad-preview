"""Score previously recorded semantic-review decisions against separate gold."""
from __future__ import annotations

from nexus.process.semantic_review import InternalReviewReport, ReviewFinding, ReviewerDecision, Verdict


def evaluate_review_report(report: InternalReviewReport, gold: dict[str, Verdict]) -> dict:
    """Return a three-way confusion matrix and explicit unreviewed counts.

    Gold must be independently prepared and access-filtered by the host. This
    scorer does not verify reviewer identity, evidence semantics or isolation.
    """
    if (not isinstance(report, InternalReviewReport) or not isinstance(gold, dict) or len(gold) > 10_000 or
            any(not isinstance(key, str) or not key.strip() or len(key) > 512 or not isinstance(value, Verdict)
                for key, value in gold.items())):
        raise ValueError("invalid review evaluation inputs")
    findings = {}
    for finding in report.findings:
        if not isinstance(finding, ReviewFinding):
            raise ValueError("invalid finding")
        if finding.obligation_id in findings or finding.obligation_id not in gold:
            raise ValueError("duplicate or unknown obligation")
        if finding.status == "reviewed":
            if not isinstance(finding.decision, ReviewerDecision):
                raise ValueError("reviewed finding has no decision")
        elif finding.status not in ("no_evidence", "review_failed", "not_reviewed") or finding.decision is not None:
            raise ValueError("invalid finding")
        findings[finding.obligation_id] = finding
    labels = tuple(item.value for item in Verdict)
    matrix = {expected: {actual: 0 for actual in labels} for expected in labels}
    unreviewed = {"missing": 0, "no_evidence": 0, "review_failed": 0, "not_reviewed": 0}
    for obligation_id, expected in gold.items():
        finding = findings.get(obligation_id)
        if finding is None:
            unreviewed["missing"] += 1
        elif finding.status != "reviewed":
            unreviewed[finding.status] += 1
        else:
            matrix[expected.value][finding.decision.verdict.value] += 1
    evaluated = sum(sum(row.values()) for row in matrix.values())
    support_true = matrix[Verdict.SUPPORTS.value][Verdict.SUPPORTS.value]
    support_predicted = sum(matrix[label][Verdict.SUPPORTS.value] for label in labels)
    return {"schema_version": "1.0", "confusion_matrix": matrix,
            "total_gold": len(gold), "reviewed": evaluated, "unreviewed": unreviewed,
            "support_precision": support_true / support_predicted if support_predicted else None,
            "support_predictions": support_predicted,
            "limitations": ["Gold independence, annotation quality, reviewer identity and evidence authorization are not verified.",
                            "Measures supplied verdicts only, not citation support or general reliability."]}
