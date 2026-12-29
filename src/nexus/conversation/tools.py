"""Real local tools over a corpus fully authorized by the trusted host.

These are experimental candidate tools, not an authorized Atlas or ProcessRAG.
The local lab must never be used as a multi-user ACL boundary.
"""
from __future__ import annotations

from dataclasses import dataclass

from nexus.core.models import EvidenceSpan
from nexus.local_lab import LocalLab
from nexus.process.local_retrieval import LocalTraceEvent, explore_local_requirements


@dataclass(frozen=True, slots=True)
class CandidateRequirementHit:
    evidence: EvidenceSpan
    text: str
    action: str
    prerequisite: str
    hops_from_seed: int


@dataclass(frozen=True, slots=True)
class CandidateConditionalHit:
    evidence: EvidenceSpan
    text: str
    action: str
    prerequisites: tuple[str, ...]
    guard_text: str | None
    guard_marker: str | None


@dataclass(frozen=True, slots=True)
class CandidateConflictHit:
    evidence: EvidenceSpan
    text: str
    side: str


@dataclass(frozen=True, slots=True)
class CandidateConflictPair:
    positive: CandidateConflictHit
    negative: CandidateConflictHit


@dataclass(frozen=True, slots=True)
class CandidateRequirements:
    hits: tuple[CandidateRequirementHit, ...]
    truncated: bool
    gaps: tuple[str, ...] = ()
    trace: tuple[LocalTraceEvent, ...] = ()
    conditional_hits: tuple[CandidateConditionalHit, ...] = ()
    conflict_pairs: tuple[CandidateConflictPair, ...] = ()


def find_candidate_requirements(lab: LocalLab, query: str, *, limit: int = 5,
                                seed_spans: tuple[EvidenceSpan, ...] = ()) -> CandidateRequirements:
    """Explore bounded textual requirement candidates and verify each source span.

    Labels are joined by exact equality, not resolved semantically. Results are
    unvalidated candidates and must not be presented as official policy.
    """
    result = explore_local_requirements(lab, query, limit=limit, max_hops=2, seed_spans=seed_spans)
    hits = tuple(CandidateRequirementHit(item.evidence.span, item.evidence.text,
                                         item.action, item.prerequisite, item.hops_from_seed)
                 for item in result.requirements)
    conditional = tuple(CandidateConditionalHit(item.evidence.span, item.evidence.text, item.action,
                                                  item.prerequisites, item.guard_text, item.guard_marker)
                        for item in result.conditional_requirements)
    conflicts = tuple(CandidateConflictPair(CandidateConflictHit(item.positive.span, item.positive.text, "positive"),
                                            CandidateConflictHit(item.negative.span, item.negative.text, "negative"))
                      for item in result.conflicts)
    return CandidateRequirements(hits, result.truncated, result.gaps, result.trace, conditional, conflicts)
