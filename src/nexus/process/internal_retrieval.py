"""Bounded host-only procedural exploration, not a publication boundary."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from nexus.atlas.extraction import extract_requirements
from nexus.atlas.navigation import InternalExpansion
from nexus.core.budget import BudgetExhausted, CumulativeBudget
from nexus.ingestion.text import parse_utf8
from nexus.security.transactional import InternalSearchHit, MemoryEvidenceAuthority
from nexus.process.conflicts import LiteralConflictCandidate
from nexus.process.conditional_extraction import ConditionalRequirement


@dataclass(frozen=True, slots=True)
class ObligationQuery:
    """Host-supplied information need; lexical matches do not prove support."""
    obligation_id: str
    description: str
    query: str

    def __post_init__(self) -> None:
        for value, maximum in ((self.obligation_id, 512), (self.description, 1000), (self.query, 1000)):
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise ValueError("invalid obligation query")
            try:
                value.encode("utf-8", errors="strict")
            except UnicodeEncodeError as exc:
                raise ValueError("invalid obligation query") from exc


@dataclass(frozen=True, slots=True, repr=False)
class InternalProceduralResult:
    """Host-only, potentially incomplete candidates; never deliver to clients."""

    hits: tuple[InternalSearchHit, ...]
    expansion: InternalExpansion | None
    stop_reason: str
    gaps: tuple[str, ...]
    conflicts: tuple[LiteralConflictCandidate, ...] = ()
    conflict_scan_completed: bool = False
    conditionals: tuple[ConditionalRequirement, ...] = ()
    conditional_scan_completed: bool = False
    obligation_hits: tuple[tuple[str, tuple[InternalSearchHit, ...]], ...] = ()


def explore_internal(authority: MemoryEvidenceAuthority, session: object, query: str, *,
                     snapshot_id: str, budget: CumulativeBudget, limit: int = 5,
                     max_hops: int = 2, max_edges: int = 100,
                     as_of: datetime | None = None,
                     obligations: tuple[ObligationQuery, ...] = ()) -> InternalProceduralResult:
    """Search filtered sources and expand labels extracted from retrieved chunks.

    Budget exhaustion discards the interrupted stage but preserves completed
    search hits after session revalidation. The narrow extractor can miss or
    misinterpret context at chunk boundaries; graph candidates are not facts.
    This function is for a trusted host only, not a safe disclosure mechanism.
    """
    if not isinstance(authority, MemoryEvidenceAuthority) or not isinstance(budget, CumulativeBudget):
        raise ValueError("authority and cumulative budget are required")
    if type(max_hops) is not int or not 0 <= max_hops <= 10 or type(max_edges) is not int or not 1 <= max_edges <= 1000:
        raise ValueError("invalid expansion limits")
    if (not isinstance(obligations, tuple) or len(obligations) > 10 or
            any(not isinstance(item, ObligationQuery) for item in obligations) or
            len({item.obligation_id for item in obligations}) != len(obligations)):
        raise ValueError("invalid obligations")
    hits: tuple[InternalSearchHit, ...] = ()
    expansion = None
    conflicts: tuple[LiteralConflictCandidate, ...] = ()
    conflict_scan_completed = False
    conditionals: tuple[ConditionalRequirement, ...] = ()
    conditional_scan_completed = False
    obligation_hits: list[tuple[str, tuple[InternalSearchHit, ...]]] = []
    reason = "completed"
    gaps = ["Candidate extraction and process coverage are not semantically validated.",
            "Conditions, conflicts, authority and ordering have not been resolved."]
    try:
        hits = authority.search_internal(session, query, snapshot_id=snapshot_id, limit=limit, budget=budget,
                                         as_of=as_of)
        if len(hits) == limit:
            gaps.append("The search result limit was reached; other chunks may have been omitted.")
        for obligation in obligations:
            matches = authority.search_internal(session, obligation.query, snapshot_id=snapshot_id,
                                                limit=limit, budget=budget, as_of=as_of)
            obligation_hits.append((obligation.obligation_id, matches))
            if len(matches) == limit:
                gaps.append("A targeted search reached its result limit.")
        selected = {hit.span.evidence_id: hit for hit in hits}
        for _, matches in obligation_hits:
            selected.update({hit.span.evidence_id: hit for hit in matches})
        seeds: list[str] = []
        seed_limit_reached = False
        for hit in selected.values():
            budget.check_deadline()
            parsed = parse_utf8(hit.quote.encode("utf-8"), revision_id=hit.span.document_revision_id)
            extracted = extract_requirements(parsed, max_sentences=1000, max_relations=100)
            if extracted.truncated and "Seed extraction was truncated." not in gaps:
                gaps.append("Seed extraction was truncated.")
            for candidate in extracted.relations:
                for label in (candidate.action, candidate.prerequisite):
                    if label not in seeds:
                        if len(seeds) < 20:
                            seeds.append(label)
                        else:
                            seed_limit_reached = True
        if seed_limit_reached:
            gaps.append("The seed limit was reached; some labels were omitted.")
        if seeds:
            expansion = authority.expand_atlas_internal(session, tuple(seeds), snapshot_id=snapshot_id,
                                                        max_hops=max_hops, max_edges=max_edges, budget=budget,
                                                        as_of=as_of)
            if expansion.truncated:
                gaps.append("Graph construction or expansion was truncated.")
        elif selected:
            gaps.append("No requirement labels were found in the selected chunks.")
        if selected:
            seed_spans = {hit.span.evidence_id: hit.span for hit in selected.values()}
            if expansion is not None:
                seed_spans.update({edge.evidence.evidence_id: edge.evidence for edge in expansion.edges})
            scan = authority.find_literal_conflicts_internal(session, tuple(seed_spans.values()),
                                                              snapshot_id=snapshot_id, budget=budget, as_of=as_of)
            conflicts = scan.conflicts
            conflict_scan_completed = True
            if scan.truncated:
                gaps.append("The literal conflict scan was truncated.")
            extracted = authority.extract_conditionals_internal(session, tuple(seed_spans.values()),
                                                                 snapshot_id=snapshot_id, budget=budget,
                                                                 as_of=as_of)
            conditionals = extracted.candidates
            conditional_scan_completed = True
            if extracted.truncated:
                gaps.append("The conditional extraction was truncated.")
    except BudgetExhausted:
        reason = "budget_exhausted"
        gaps.append("The budget was exhausted; the interrupted stage was discarded.")
    # A policy change between stages must invalidate even a partial result.
    authority.validate_internal_session(session, snapshot_id=snapshot_id)
    if not hits and not any(matches for _, matches in obligation_hits) and reason == "completed":
        reason = "not_found"
    return InternalProceduralResult(hits, expansion, reason, tuple(gaps), conflicts, conflict_scan_completed,
                                    conditionals, conditional_scan_completed, tuple(obligation_hits))
