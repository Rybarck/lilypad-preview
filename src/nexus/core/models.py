"""Immutable, validated value objects; not an authorization or retrieval engine.

Offsets are zero-based Unicode code-point positions in the exact decoded revision
text, with an exclusive end. quote_sha256 hashes that substring as UTF-8. Source
normalization and the validity of a quote require a document store and are not
verified by these value objects.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import re


def _text(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _nonnegative(name: str, value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def _items(name: str, value: tuple, kind: type, *, nonempty: bool = False) -> None:
    if not isinstance(value, tuple) or any(not isinstance(item, kind) for item in value):
        raise ValueError(f"{name} must be a tuple of {kind.__name__}")
    if nonempty and not value:
        raise ValueError(f"{name} must not be empty")


def _utc(name: str, value: datetime | None) -> None:
    if value is not None and (not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() != timezone.utc.utcoffset(value)):
        raise ValueError(f"{name} must be a UTC-aware datetime")


class Origin(str, Enum):
    EXPLICIT = "explicit"
    INFERRED = "inferred"
    OBSERVED = "observed"
    HUMAN_VALIDATED = "human_validated"


class ClaimStatus(str, Enum):
    CANDIDATE = "candidate"
    VALIDATED = "validated"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
    CONFLICTING = "conflicting"


class RelationType(str, Enum):
    BELONGS_TO = "BELONGS_TO"
    HAS_STEP = "HAS_STEP"
    REQUIRES = "REQUIRES"
    PRECEDES = "PRECEDES"
    GUARDED_BY = "GUARDED_BY"
    GOVERNED_BY = "GOVERNED_BY"
    PERFORMED_BY = "PERFORMED_BY"
    USES = "USES"
    SUPPORTED_BY = "SUPPORTED_BY"
    CONTRADICTS = "CONTRADICTS"
    SUPERSEDES = "SUPERSEDES"
    RELATED_TO = "RELATED_TO"


class ObligationStatus(str, Enum):
    UNKNOWN = "unknown"
    SUPPORTED = "supported"
    CONFLICTING = "conflicting"
    NOT_APPLICABLE = "not_applicable"


class BundleStatus(str, Enum):
    SUFFICIENT = "sufficient"
    PARTIAL = "partial"
    NOT_FOUND = "not_found"


def _enum(name: str, value: Enum, kind: type[Enum]) -> None:
    if not isinstance(value, kind):
        raise ValueError(f"{name} must be a {kind.__name__}")


@dataclass(frozen=True, slots=True)
class EvidenceSpan:
    evidence_id: str
    document_revision_id: str
    start: int
    end: int
    quote_sha256: str

    def __post_init__(self) -> None:
        _text("evidence_id", self.evidence_id)
        _text("document_revision_id", self.document_revision_id)
        _nonnegative("start", self.start)
        _nonnegative("end", self.end)
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        if not isinstance(self.quote_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", self.quote_sha256):
            raise ValueError("quote_sha256 must be a lowercase SHA-256 hex digest")


@dataclass(frozen=True, slots=True)
class SupportGroup:
    """All referenced spans are needed; separate groups are alternatives."""
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _items("evidence_ids", self.evidence_ids, str, nonempty=True)
        for item in self.evidence_ids:
            _text("evidence_id", item)
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("duplicate evidence id within support group")


@dataclass(frozen=True, slots=True)
class Step:
    step_id: str
    process_id: str
    action: str
    actor_role_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("step_id", "process_id", "action"):
            _text(name, getattr(self, name))
        _items("actor_role_ids", self.actor_role_ids, str)
        for item in self.actor_role_ids:
            _text("actor_role_id", item)


@dataclass(frozen=True, slots=True)
class Relation:
    """REQUIRES points action→prerequisite; PRECEDES points earlier→later.

    No precedence, adjacency, ordering or execution is inferred by this model.
    An unsupported relation may only be a candidate or rejected.
    """
    relation_id: str
    tenant_id: str
    source_id: str
    target_id: str
    relation_type: RelationType
    origin: Origin
    status: ClaimStatus
    support: tuple[SupportGroup, ...] = ()
    condition_id: str | None = None
    branch_id: str | None = None

    def __post_init__(self) -> None:
        for name in ("relation_id", "tenant_id", "source_id", "target_id"):
            _text(name, getattr(self, name))
        _enum("relation_type", self.relation_type, RelationType)
        _enum("origin", self.origin, Origin)
        _enum("status", self.status, ClaimStatus)
        _items("support", self.support, SupportGroup)
        for name in ("condition_id", "branch_id"):
            if getattr(self, name) is not None:
                _text(name, getattr(self, name))
        if not self.support and self.status not in (ClaimStatus.CANDIDATE, ClaimStatus.REJECTED):
            raise ValueError("unsupported relations may only be candidates or rejected")


@dataclass(frozen=True, slots=True)
class ProcessCandidate:
    process_id: str
    name: str
    steps: tuple[Step, ...] = ()
    relations: tuple[Relation, ...] = ()

    def __post_init__(self) -> None:
        _text("process_id", self.process_id)
        _text("name", self.name)
        _items("steps", self.steps, Step)
        _items("relations", self.relations, Relation)
        if any(step.process_id != self.process_id for step in self.steps):
            raise ValueError("every step must belong to this process")
        if len({step.step_id for step in self.steps}) != len(self.steps):
            raise ValueError("duplicate step id")
        if len({relation.relation_id for relation in self.relations}) != len(self.relations):
            raise ValueError("duplicate relation id")


@dataclass(frozen=True, slots=True)
class RetrievalBudget:
    max_tokens: int
    max_candidates: int
    max_graph_hops: int
    max_iterations: int
    max_latency_ms: int
    max_fanout: int

    def __post_init__(self) -> None:
        for name in ("max_tokens", "max_candidates", "max_graph_hops", "max_iterations", "max_latency_ms", "max_fanout"):
            _nonnegative(name, getattr(self, name))


@dataclass(frozen=True, slots=True)
class RetrievalRequest:
    """Authorization is provided separately as an opaque trusted session."""
    query: str
    budget: RetrievalBudget
    as_of: datetime | None = None
    snapshot_id: str | None = None

    def __post_init__(self) -> None:
        _text("query", self.query)
        if not isinstance(self.budget, RetrievalBudget):
            raise ValueError("budget must be a RetrievalBudget")
        _utc("as_of", self.as_of)
        if self.snapshot_id is not None:
            _text("snapshot_id", self.snapshot_id)


@dataclass(frozen=True, slots=True)
class Obligation:
    obligation_id: str
    description: str
    status: ObligationStatus
    justification: str | None = None
    evidence_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _text("obligation_id", self.obligation_id)
        _text("description", self.description)
        _enum("status", self.status, ObligationStatus)
        _items("evidence_ids", self.evidence_ids, str)
        for item in self.evidence_ids:
            _text("evidence_id", item)
        if self.justification is not None:
            _text("justification", self.justification)
        if self.status is ObligationStatus.SUPPORTED and not self.evidence_ids:
            raise ValueError("supported obligations need evidence")
        if self.status in (ObligationStatus.CONFLICTING, ObligationStatus.NOT_APPLICABLE) and not self.justification:
            raise ValueError("conflicting or not applicable obligations need justification")


@dataclass(frozen=True, slots=True)
class KnowledgeGap:
    description: str
    obligation_id: str | None = None

    def __post_init__(self) -> None:
        _text("description", self.description)
        if self.obligation_id is not None:
            _text("obligation_id", self.obligation_id)


@dataclass(frozen=True, slots=True)
class Conflict:
    description: str
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _text("description", self.description)
        _items("evidence_ids", self.evidence_ids, str, nonempty=True)
        for item in self.evidence_ids:
            _text("evidence_id", item)


@dataclass(frozen=True, slots=True)
class RetrievalTrace:
    """Public trace; implementations must not include unauthorized metadata."""
    stop_reason: str
    events: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _text("stop_reason", self.stop_reason)
        _items("events", self.events, str)
        for item in self.events:
            _text("event", item)


@dataclass(frozen=True, slots=True)
class ConditionalCandidate:
    """Unvalidated literal guard or nonexclusive OR; never an executable rule."""
    candidate_id: str
    action: str
    prerequisites: tuple[str, ...]
    guard_marker: str | None
    guard_text: str | None
    evidence_id: str

    def __post_init__(self) -> None:
        for name in ("candidate_id", "action", "evidence_id"):
            _text(name, getattr(self, name))
        _items("prerequisites", self.prerequisites, str, nonempty=True)
        for item in self.prerequisites:
            _text("prerequisite", item)
        if self.guard_marker is None and self.guard_text is None:
            if len(self.prerequisites) != 2:
                raise ValueError("an alternative requires two prerequisites")
        elif self.guard_marker in ("se", "caso", "exceto se", "salvo se"):
            _text("guard_text", self.guard_text)
            if len(self.prerequisites) != 1:
                raise ValueError("a guard requires one prerequisite")
        else:
            raise ValueError("invalid guard")


@dataclass(frozen=True, slots=True)
class EvidenceBundle:
    """Sufficient means sufficient for identified obligations, not completeness.

    Referential checks cover only IDs carried in this bundle. They do not check
    that evidence is genuine, current, accessible, semantically supportive or
    tenant-correct; those checks require stores, authorization and validation.
    """
    query: str
    snapshot_id: str
    status: BundleStatus
    process_candidates: tuple[ProcessCandidate, ...]
    evidence: tuple[EvidenceSpan, ...]
    obligations: tuple[Obligation, ...]
    conflicts: tuple[Conflict, ...]
    missing_information: tuple[KnowledgeGap, ...]
    trace: RetrievalTrace
    schema_version: str = "1.0"
    conditional_candidates: tuple[ConditionalCandidate, ...] = ()

    def __post_init__(self) -> None:
        _text("query", self.query)
        _text("snapshot_id", self.snapshot_id)
        _text("schema_version", self.schema_version)
        _enum("status", self.status, BundleStatus)
        for name, kind in (("process_candidates", ProcessCandidate), ("evidence", EvidenceSpan), ("obligations", Obligation), ("conflicts", Conflict), ("missing_information", KnowledgeGap)):
            _items(name, getattr(self, name), kind)
        if not isinstance(self.trace, RetrievalTrace):
            raise ValueError("trace must be a RetrievalTrace")
        _items("conditional_candidates", self.conditional_candidates, ConditionalCandidate)
        if self.conditional_candidates and self.schema_version != "1.1":
            raise ValueError("conditional candidates require schema version 1.1")
        if len({candidate.candidate_id for candidate in self.conditional_candidates}) != len(self.conditional_candidates):
            raise ValueError("duplicate conditional candidate id")
        process_ids = {process.process_id for process in self.process_candidates}
        if len(process_ids) != len(self.process_candidates):
            raise ValueError("duplicate process id")
        obligation_ids = {obligation.obligation_id for obligation in self.obligations}
        if len(obligation_ids) != len(self.obligations):
            raise ValueError("duplicate obligation id")
        if any(gap.obligation_id is not None and gap.obligation_id not in obligation_ids
               for gap in self.missing_information):
            raise ValueError("gap references obligation absent from the bundle")
        available = {span.evidence_id for span in self.evidence}
        if len(available) != len(self.evidence):
            raise ValueError("duplicate evidence id")
        referenced = {eid for obligation in self.obligations for eid in obligation.evidence_ids}
        referenced.update(eid for conflict in self.conflicts for eid in conflict.evidence_ids)
        referenced.update(eid for process in self.process_candidates for relation in process.relations for group in relation.support for eid in group.evidence_ids)
        referenced.update(candidate.evidence_id for candidate in self.conditional_candidates)
        if not referenced.issubset(available):
            raise ValueError("bundle references evidence absent from the bundle")
        if self.status is BundleStatus.SUFFICIENT and (not self.obligations or self.missing_information or self.conflicts or any(o.status not in (ObligationStatus.SUPPORTED, ObligationStatus.NOT_APPLICABLE) for o in self.obligations)):
            raise ValueError("sufficient requires resolved identified obligations without gaps or conflicts")
