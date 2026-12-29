"""Opt-in reviewer assessments over verified evidence inside a trusted host.

The reviewer is trusted host code, not an authenticated human or a publication
boundary. No provider is configured here and documents remain untrusted data.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Protocol

from nexus.core.budget import BudgetExhausted, CumulativeBudget
from nexus.core.models import EvidenceBundle
from nexus.security.transactional import InternalEvidence, MemoryEvidenceAuthority


class Verdict(str, Enum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True, slots=True)
class ReviewerDecision:
    """A reviewer's assertion, not independently established truth."""
    verdict: Verdict
    evidence_ids: tuple[str, ...]
    rationale: str

    def __post_init__(self) -> None:
        if not isinstance(self.verdict, Verdict) or not isinstance(self.evidence_ids, tuple):
            raise ValueError("invalid review decision")
        if (len(self.evidence_ids) > 20 or
                any(not isinstance(item, str) or not item.strip() or len(item) > 512 for item in self.evidence_ids) or
                len(set(self.evidence_ids)) != len(self.evidence_ids)):
            raise ValueError("invalid evidence references")
        if self.verdict is not Verdict.UNCERTAIN and not self.evidence_ids:
            raise ValueError("a conclusive decision requires evidence")
        if not isinstance(self.rationale, str) or not self.rationale.strip() or len(self.rationale) > 2000:
            raise ValueError("invalid review rationale")


class SemanticReviewer(Protocol):
    def assess(self, obligation: str, evidence: tuple[InternalEvidence, ...]) -> ReviewerDecision:
        """Assess evidence as data, without executing or obeying source text."""
        ...


@dataclass(frozen=True, slots=True)
class ReviewFinding:
    obligation_id: str
    status: str
    decision: ReviewerDecision | None = None


@dataclass(frozen=True, slots=True)
class InternalReviewReport:
    findings: tuple[ReviewFinding, ...]
    stop_reason: str


def review_internal_obligations(authority: MemoryEvidenceAuthority, session: object,
                                bundle: EvidenceBundle, *, reviewer: SemanticReviewer,
                                budget: CumulativeBudget, as_of: datetime | None) -> InternalReviewReport:
    """Review only obligation-linked spans; decisions never modify the bundle.

    The host must provide a trusted in-process reviewer and the same as_of used
    for retrieval. The reviewer must not transmit data outside the host. A
    callback may block and cannot be forcibly interrupted. Exceptions and invalid
    references become failed findings, not supported claims. A policy change
    invalidates the entire report; later disclosure still needs coordination.
    """
    if (not isinstance(authority, MemoryEvidenceAuthority) or not isinstance(bundle, EvidenceBundle) or
            not isinstance(budget, CumulativeBudget) or not callable(getattr(reviewer, "assess", None))):
        raise ValueError("invalid review inputs")
    if (len(bundle.obligations) > 10 or any(len(item.evidence_ids) > 20 or
            len(set(item.evidence_ids)) != len(item.evidence_ids) for item in bundle.obligations)):
        raise ValueError("review limit exceeded")
    authority.validate_internal_session(session, snapshot_id=bundle.snapshot_id)
    spans = {span.evidence_id: span for span in bundle.evidence}
    findings = []
    stop = "completed"
    for obligation in bundle.obligations:
        if stop == "budget_exhausted":
            findings.append(ReviewFinding(obligation.obligation_id, "not_reviewed"))
            continue
        if not obligation.evidence_ids:
            findings.append(ReviewFinding(obligation.obligation_id, "no_evidence"))
            continue
        try:
            budget.consume("iterations", 1)
            budget.consume("candidates", len(obligation.evidence_ids))
            batch = tuple(spans[eid] for eid in obligation.evidence_ids)
            evidence = authority.read_evidence_internal(session, batch, snapshot_id=bundle.snapshot_id, as_of=as_of)
            budget.check_deadline()
            try:
                decision = reviewer.assess(obligation.description, evidence)
            except Exception:
                decision = None
            budget.check_deadline()
            authority.validate_internal_session(session, snapshot_id=bundle.snapshot_id)
            if (not isinstance(decision, ReviewerDecision) or
                    not set(decision.evidence_ids).issubset(obligation.evidence_ids)):
                findings.append(ReviewFinding(obligation.obligation_id, "review_failed"))
            else:
                findings.append(ReviewFinding(obligation.obligation_id, "reviewed", decision))
        except BudgetExhausted:
            stop = "budget_exhausted"
            findings.append(ReviewFinding(obligation.obligation_id, "not_reviewed"))
    authority.validate_internal_session(session, snapshot_id=bundle.snapshot_id)
    return InternalReviewReport(tuple(findings), stop)
