"""Evaluate structural evidence availability in a trusted context.

The caller supplies evidence IDs already checked for the current principal,
snapshot and policy. This function performs no I/O, authorization, semantic
validation or publication. It must not be used to probe restricted support.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from nexus.core.models import SupportGroup

MAX_GROUPS = 1000
MAX_REFERENCES = 10000
MAX_AVAILABLE = 10000


class SupportAvailability(str, Enum):
    NO_SUPPORT = "no_support"
    INCOMPLETE = "incomplete"
    COMPLETE = "complete"


@dataclass(frozen=True, slots=True)
class SupportAssessment:
    """Indices identify complete alternatives in the caller's original tuple."""

    availability: SupportAvailability
    complete_group_indices: tuple[int, ...]


def assess_support(groups: tuple[SupportGroup, ...], available_ids: frozenset[str]) -> SupportAssessment:
    """Check AND within a group and OR across groups; never infer truth.

    Empty support is distinct from a declared but incomplete support group.
    Complete means IDs are present, not that their content supports the claim.
    Finite input limits bound this synchronous operation; exceeding them fails
    explicitly instead of silently assessing a partial set of alternatives.
    """
    if not isinstance(groups, tuple) or len(groups) > MAX_GROUPS:
        raise ValueError("invalid support groups or group limit exceeded")
    if any(not isinstance(group, SupportGroup) for group in groups):
        raise ValueError("groups must contain SupportGroup values")
    if sum(len(group.evidence_ids) for group in groups) > MAX_REFERENCES:
        raise ValueError("support reference limit exceeded")
    if not isinstance(available_ids, frozenset) or len(available_ids) > MAX_AVAILABLE:
        raise ValueError("invalid available IDs or availability limit exceeded")
    if any(not isinstance(item, str) or not item.strip() for item in available_ids):
        raise ValueError("available IDs must be nonempty strings")
    if not groups:
        return SupportAssessment(SupportAvailability.NO_SUPPORT, ())
    complete = tuple(index for index, group in enumerate(groups)
                     if all(evidence_id in available_ids for evidence_id in group.evidence_ids))
    return SupportAssessment(SupportAvailability.COMPLETE if complete else SupportAvailability.INCOMPLETE, complete)
