"""Conservative local baseline, not a general semantic entailment model."""
from __future__ import annotations

import re

from nexus.atlas.extraction import extract_requirements
from nexus.ingestion.text import parse_utf8
from nexus.process.semantic_review import ReviewerDecision, Verdict
from nexus.security.transactional import InternalEvidence


def _canonical(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text.strip().removesuffix(".").strip()).casefold()


class LiteralRequirementReviewer:
    """Recognize only an identical single simple requirement; abstain otherwise.

    This is a lexical baseline. Matching one sentence cannot establish context,
    validity, authority or general semantic equivalence. It does not execute
    source text and does not make network calls.
    """

    def assess(self, obligation: str, evidence: tuple[InternalEvidence, ...]) -> ReviewerDecision:
        if not isinstance(obligation, str) or not isinstance(evidence, tuple) or len(evidence) > 20:
            raise ValueError("invalid review inputs")
        if len(obligation) > 500 or "\n" in obligation or "\r" in obligation:
            return ReviewerDecision(Verdict.UNCERTAIN, (), "The obligation is outside the literal baseline grammar.")
        parsed = parse_utf8(obligation.encode("utf-8"), revision_id="review-obligation")
        if len(extract_requirements(parsed).relations) != 1:
            return ReviewerDecision(Verdict.UNCERTAIN, (), "The obligation is outside the literal baseline grammar.")
        matches = []
        for item in evidence:
            if not isinstance(item, InternalEvidence) or len(item.quote) > 500 or "\n" in item.quote or "\r" in item.quote:
                continue
            if _canonical(item.quote) == _canonical(obligation):
                matches.append(item.span.evidence_id)
        if matches and len(matches) == len(evidence):
            return ReviewerDecision(Verdict.SUPPORTS, tuple(dict.fromkeys(matches)),
                                    "The complete retrieved excerpt matches the simple requirement literally; context is not validated.")
        return ReviewerDecision(Verdict.UNCERTAIN, (), "Evidence is absent, mixed, or does not match literally.")
