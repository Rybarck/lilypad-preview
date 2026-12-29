"""Host-only resolver for explicitly reviewed aliases in one snapshot.

The reviewer identity and permission must be authenticated by the trusted host.
This module does not authorize disclosure, validate semantic equivalence, or
persist reviews. It never guesses an alias from lexical or model similarity.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from nexus.core.documents import verify_evidence_span
from nexus.core.models import EvidenceSpan
from nexus.storage.snapshot import ImmutableSnapshot

MAX_REVIEWS = 1000
MAX_NAME_CHARS = 512


class AliasResolutionStatus(str, Enum):
    APPROVED = "approved"
    AMBIGUOUS = "ambiguous"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class AliasReview:
    alias: str
    canonical: str
    reviewer: str
    accepted: bool
    evidence: EvidenceSpan


@dataclass(frozen=True, slots=True)
class AliasResolution:
    status: AliasResolutionStatus
    canonical: str | None
    evidence: tuple[EvidenceSpan, ...]


def _name(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= MAX_NAME_CHARS


class ReviewedAliases:
    """Review decisions bound to a trusted immutable snapshot and tenant.

    Alias keys use exact text. Opposing decisions or different accepted targets
    for the same alias are ambiguous; they never silently select a target.
    Reviewer authentication and current ACL are obligations of the host.
    """
    def __init__(self, snapshot: ImmutableSnapshot, reviews: tuple[AliasReview, ...]) -> None:
        if not isinstance(snapshot, ImmutableSnapshot):
            raise ValueError("invalid snapshot")
        if not isinstance(reviews, tuple) or len(reviews) > MAX_REVIEWS or any(not isinstance(r, AliasReview) for r in reviews):
            raise ValueError("invalid reviews")
        records = {record.revision.revision_id: record for record in snapshot.records}
        grouped: dict[str, list[AliasReview]] = {}
        for review in reviews:
            if (not _name(review.alias) or not _name(review.canonical) or not _name(review.reviewer) or
                    type(review.accepted) is not bool or not isinstance(review.evidence, EvidenceSpan)):
                raise ValueError("invalid review")
            record = records.get(review.evidence.document_revision_id)
            if record is None:
                raise ValueError("evidence outside snapshot")
            quote = verify_evidence_span(record.revision, record.text, review.evidence)
            # Presence is not semantic validation; the trusted review is still required.
            if review.alias not in quote or review.canonical not in quote:
                raise ValueError("review names absent from evidence")
            grouped.setdefault(review.alias, []).append(review)
        self.tenant_id = snapshot.tenant_id
        self.snapshot_id = snapshot.snapshot_id
        self._groups = {key: tuple(value) for key, value in grouped.items()}

    def resolve(self, alias: str) -> AliasResolution:
        if not _name(alias):
            raise ValueError("invalid alias")
        decisions = self._groups.get(alias, ())
        if not decisions:
            return AliasResolution(AliasResolutionStatus.UNKNOWN, None, ())
        approved = {review.canonical for review in decisions if review.accepted}
        rejected = {review.canonical for review in decisions if not review.accepted}
        evidence = tuple(dict.fromkeys(review.evidence for review in decisions))
        if len(approved) > 1 or approved & rejected:
            return AliasResolution(AliasResolutionStatus.AMBIGUOUS, None, evidence)
        if len(approved) == 1:
            canonical = next(iter(approved))
            supporting = tuple(dict.fromkeys(review.evidence for review in decisions
                                             if review.accepted and review.canonical == canonical))
            return AliasResolution(AliasResolutionStatus.APPROVED, canonical, supporting)
        return AliasResolution(AliasResolutionStatus.REJECTED, None, evidence)
