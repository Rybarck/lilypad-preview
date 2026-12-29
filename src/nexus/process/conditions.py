"""Declarative process condition candidates, independent of a runtime.

These objects validate references, not evidence authenticity, semantic support,
tenant authorization or whether a predicate is true. Text is inert data. AND/OR
here describes applicability and is separate from the evidence support groups.
No branch order or exclusivity is inferred.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from nexus.core.models import ClaimStatus, EvidenceSpan, Origin, Step, SupportGroup


class ConditionOperator(str, Enum):
    AND = "AND"
    OR = "OR"


def _text(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _references(value: object, name: str, *, nonempty: bool = False) -> None:
    if not isinstance(value, tuple) or (nonempty and not value):
        raise ValueError(f"{name} must be a tuple" + (" with at least one item" if nonempty else ""))
    for entry in value:
        _text(entry, name)
    if len(set(value)) != len(value):
        raise ValueError(f"{name} contains duplicates")


def _claim(origin: object, status: object, support: object) -> None:
    if not isinstance(origin, Origin) or not isinstance(status, ClaimStatus):
        raise ValueError("origin and status must be validated enum values")
    if not isinstance(support, tuple) or any(not isinstance(group, SupportGroup) for group in support):
        raise ValueError("support must be a tuple of SupportGroup")
    if not support and status not in (ClaimStatus.CANDIDATE, ClaimStatus.REJECTED):
        raise ValueError("claims without support can only be candidate or rejected")


@dataclass(frozen=True, slots=True)
class Condition:
    condition_id: str
    tenant_id: str
    process_id: str
    statement: str
    origin: Origin
    status: ClaimStatus
    support: tuple[SupportGroup, ...] = ()

    def __post_init__(self) -> None:
        for name in ("condition_id", "tenant_id", "process_id", "statement"):
            _text(getattr(self, name), name)
        _claim(self.origin, self.status, self.support)


@dataclass(frozen=True, slots=True)
class ConditionGroup:
    """One-level combination: OR means at least one, not exclusive choice."""
    group_id: str
    tenant_id: str
    process_id: str
    operator: ConditionOperator
    condition_ids: tuple[str, ...]
    origin: Origin
    status: ClaimStatus
    support: tuple[SupportGroup, ...] = ()

    def __post_init__(self) -> None:
        for name in ("group_id", "tenant_id", "process_id"):
            _text(getattr(self, name), name)
        if not isinstance(self.operator, ConditionOperator):
            raise ValueError("operator must be a ConditionOperator")
        _references(self.condition_ids, "condition_ids", nonempty=True)
        _claim(self.origin, self.status, self.support)


@dataclass(frozen=True, slots=True)
class Branch:
    """Steps are an unordered membership set; None guard means unspecified."""
    branch_id: str
    tenant_id: str
    process_id: str
    step_ids: tuple[str, ...]
    guard_group_id: str | None
    origin: Origin
    status: ClaimStatus
    support: tuple[SupportGroup, ...] = ()

    def __post_init__(self) -> None:
        for name in ("branch_id", "tenant_id", "process_id"):
            _text(getattr(self, name), name)
        _references(self.step_ids, "step_ids", nonempty=True)
        if self.guard_group_id is not None:
            _text(self.guard_group_id, "guard_group_id")
        _claim(self.origin, self.status, self.support)


@dataclass(frozen=True, slots=True)
class ProcessConditions:
    """Reference-checked aggregate; evidence IDs are local to this aggregate.

    Session, revision, source validity and the semantic meaning of the data must
    still be checked by a trusted authorized boundary. Nested groups are absent.
    """
    tenant_id: str
    process_id: str
    steps: tuple[Step, ...]
    conditions: tuple[Condition, ...]
    groups: tuple[ConditionGroup, ...]
    branches: tuple[Branch, ...]
    evidence: tuple[EvidenceSpan, ...]

    def __post_init__(self) -> None:
        _text(self.tenant_id, "tenant_id")
        _text(self.process_id, "process_id")
        for name, kind in (("steps", Step), ("conditions", Condition), ("groups", ConditionGroup),
                           ("branches", Branch), ("evidence", EvidenceSpan)):
            values = getattr(self, name)
            if not isinstance(values, tuple) or any(not isinstance(item, kind) for item in values):
                raise ValueError(f"{name} must be a tuple of {kind.__name__}")
        if any(step.process_id != self.process_id for step in self.steps):
            raise ValueError("step process mismatch")
        claims = self.conditions + self.groups + self.branches
        if any(item.tenant_id != self.tenant_id or item.process_id != self.process_id for item in claims):
            raise ValueError("claim tenant or process mismatch")
        for values, attr in ((self.steps, "step_id"), (self.conditions, "condition_id"),
                             (self.groups, "group_id"), (self.branches, "branch_id"),
                             (self.evidence, "evidence_id")):
            ids = [getattr(item, attr) for item in values]
            if len(ids) != len(set(ids)):
                raise ValueError(f"duplicate {attr}")
        conditions = {item.condition_id for item in self.conditions}
        groups = {item.group_id for item in self.groups}
        steps = {item.step_id for item in self.steps}
        evidence = {item.evidence_id for item in self.evidence}
        if any(not set(group.condition_ids) <= conditions for group in self.groups):
            raise ValueError("condition group references missing condition")
        if any((branch.guard_group_id is not None and branch.guard_group_id not in groups) or
               not set(branch.step_ids) <= steps for branch in self.branches):
            raise ValueError("branch references missing group or step")
        if any(eid not in evidence for item in claims for group in item.support for eid in group.evidence_ids):
            raise ValueError("claim references missing evidence")
