"""EvidenceBundle assembly inside the trusted host, not authorized delivery."""
from __future__ import annotations

from hashlib import sha256
import json

from nexus.core.budget import CumulativeBudget
from nexus.core.documents import EffectiveStatus, effective_status
from nexus.core.models import (BundleStatus, ClaimStatus, ConditionalCandidate, Conflict, EvidenceBundle, KnowledgeGap,
                               Obligation, ObligationStatus,
                               Origin, ProcessCandidate, Relation, RelationType,
                               RetrievalRequest, RetrievalTrace, Step, SupportGroup)
from nexus.process.internal_retrieval import ObligationQuery, explore_internal
from nexus.security.transactional import MemoryEvidenceAuthority


def _identifier(*parts: str) -> str:
    return sha256(json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode("ascii")).hexdigest()


def retrieve_internal_bundle(authority: MemoryEvidenceAuthority, session: object,
                             request: RetrievalRequest, *, limit: int = 5,
                             max_edges: int = 100,
                             obligations: tuple[ObligationQuery, ...] = ()) -> EvidenceBundle:
    """Assemble an experimental bundle for the trusted host only.

    The sole candidate groups labels encountered by this query; it does not
    establish a real process boundary or prove labels are actual steps.
    ``as_of`` excludes sources demonstrably outside their validity interval;
    sources with missing bounds remain candidates with an explicit gap. Returning
    this object is not publication and cannot authorize disclosure.
    """
    if not isinstance(request, RetrievalRequest) or request.snapshot_id is None:
        raise ValueError("a request with a snapshot ID is required")
    budget = CumulativeBudget(request.budget)
    result = explore_internal(authority, session, request.query, snapshot_id=request.snapshot_id,
                              budget=budget, limit=limit,
                              max_hops=min(request.budget.max_graph_hops, 10), max_edges=max_edges,
                              as_of=request.as_of, obligations=obligations)
    spans = {hit.span.evidence_id: hit.span for hit in result.hits}
    matches_by_id = dict(result.obligation_hits)
    for _, matches in result.obligation_hits:
        spans.update({hit.span.evidence_id: hit.span for hit in matches})
    processes = ()
    edges = () if result.expansion is None else result.expansion.edges
    if edges:
        graph = result.expansion.graph
        node_by_id = {node.node_id: node for node in graph._nodes}
        process_id = _identifier("query-candidate-v1", graph.tenant_id, graph.snapshot_id, request.query)
        node_ids = {node_id for edge in edges for node_id in (edge.source_id, edge.target_id)}
        steps = tuple(Step(node_id, process_id, node_by_id[node_id].text) for node_id in sorted(node_ids))
        relations = {}
        for edge in edges:
            spans[edge.evidence.evidence_id] = edge.evidence
            relation_id = _identifier("candidate-edge-v1", graph.snapshot_id, edge.source_id,
                                      edge.target_id, edge.evidence.evidence_id)
            relations[relation_id] = Relation(relation_id, graph.tenant_id, edge.source_id, edge.target_id,
                                               RelationType.REQUIRES, Origin.EXPLICIT, ClaimStatus.CANDIDATE,
                                               (SupportGroup((edge.evidence.evidence_id,)),))
        processes = (ProcessCandidate(process_id, "Agrupamento candidato para: " + request.query,
                                      steps, tuple(relations[key] for key in sorted(relations))),)
    gaps = list(result.gaps)
    identified = tuple(Obligation(item.obligation_id, item.description, ObligationStatus.UNKNOWN,
                                  evidence_ids=tuple(hit.span.evidence_id for hit in matches_by_id.get(item.obligation_id, ())))
                       for item in obligations)
    for item in obligations:
        if item.obligation_id not in matches_by_id:
            detail = "Targeted search did not complete."
        elif not matches_by_id[item.obligation_id]:
            detail = "No evidence was found by the targeted search."
        else:
            detail = "Lexical matches have not been semantically validated."
        gaps.append(KnowledgeGap(detail, item.obligation_id))
    if request.budget.max_graph_hops > 10:
        gaps.append("Expansion is capped at 10 graph hops by the internal implementation.")
    if edges:
        gaps.append("The query grouping does not establish a process boundary or validate labels as steps.")
    conflicts = []
    for item in result.conflicts:
        spans[item.positive.evidence_id] = item.positive
        spans[item.negative.evidence_id] = item.negative
        conflicts.append(Conflict("Candidate literal disagreement; applicability and authority unresolved: " +
                                  item.action + " / " + item.prerequisite,
                                  (item.positive.evidence_id, item.negative.evidence_id)))
    conditionals = []
    for item in result.conditionals:
        spans[item.evidence.evidence_id] = item.evidence
        candidate_id = _identifier("conditional-v1", request.snapshot_id, item.evidence.evidence_id)
        conditionals.append(ConditionalCandidate(candidate_id, item.action, item.prerequisites,
                                                  item.guard_marker, item.guard_text, item.evidence.evidence_id))
    if request.as_of is not None:
        revisions = authority.evidence_revisions_internal(session, tuple(spans.values()), snapshot_id=request.snapshot_id)
        if any(effective_status(revision, request.as_of) is EffectiveStatus.UNKNOWN for revision in revisions):
            gaps.append("Some evidence has an unknown validity boundary at the requested time.")
        gaps.append("The snapshot contains at most one revision per document; historical versions may be missing.")
    status = BundleStatus.NOT_FOUND if result.stop_reason == "not_found" else BundleStatus.PARTIAL
    trace = RetrievalTrace(result.stop_reason, (
        f"Search hits retained: {len(result.hits)}.",
        f"Targeted searches completed: {len(result.obligation_hits)}.",
        f"Candidate edges returned: {len(edges)}.",
        "Expansion completed." if result.expansion is not None else "No expansion result.",
        (f"Candidate literal disagreements: {len(conflicts)}." if result.conflict_scan_completed
         else "Literal conflict scan not completed."),
        (f"Conditional candidates: {len(conditionals)}." if result.conditional_scan_completed
         else "Conditional extraction not completed."),
    ))
    bundle = EvidenceBundle(request.query, request.snapshot_id, status, processes,
                            tuple(spans[key] for key in sorted(spans)), identified, tuple(conflicts),
                            tuple(gap if isinstance(gap, KnowledgeGap) else KnowledgeGap(gap) for gap in gaps), trace,
                            schema_version="1.1" if conditionals else "1.0",
                            conditional_candidates=tuple(conditionals))
    # Prevent a policy change during bundle assembly from returning host data.
    authority.validate_internal_session(session, snapshot_id=request.snapshot_id)
    return bundle
