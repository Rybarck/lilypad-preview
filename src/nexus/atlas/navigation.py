"""Bounded navigation over a graph already filtered by the trusted host.

This module does not authorize graphs or disclose results to recipients.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from nexus.atlas.graph import InternalCandidateGraph, _CandidateEdge
from nexus.atlas.aliases import AliasResolutionStatus, ReviewedAliases
from nexus.core.models import EvidenceSpan
from nexus.core.budget import CumulativeBudget


@dataclass(frozen=True, slots=True, repr=False)
class InternalExpansion:
    """Host-only candidate edges; graph and traversal may both be incomplete."""

    graph: InternalCandidateGraph
    edges: tuple[_CandidateEdge, ...]
    truncated: bool
    alias_evidence: tuple[EvidenceSpan, ...] = ()


def expand_internal(graph: InternalCandidateGraph, seeds: tuple[str, ...], *,
                    max_hops: int = 2, max_edges: int = 100,
                    aliases: ReviewedAliases | None = None,
                    budget: CumulativeBudget | None = None) -> InternalExpansion:
    """Visit REQUIRES in either direction with bounded BFS.

    Exact labels are used by default; an optional reviewed alias set must be
    bound to this same filtered snapshot and tenant. Original edges and
    evidence are preserved; no new edge is synthesized. An optional shared
    budget charges one iteration per visited group and one candidate per
    selected edge; exhaustion raises without returning a partial expansion.

    This is a host-only primitive. Its caller must filter sources before graph
    construction; it performs no ACL checks and cannot authorize disclosure.
    """
    if not isinstance(graph, InternalCandidateGraph):
        raise ValueError("invalid graph")
    if (not isinstance(seeds, tuple) or not 1 <= len(seeds) <= 20 or
            any(not isinstance(s, str) or not s.strip() or len(s) > 500 for s in seeds)):
        raise ValueError("invalid seeds")
    if type(max_hops) is not int or not 0 <= max_hops <= 10:
        raise ValueError("invalid hop limit")
    if type(max_edges) is not int or not 1 <= max_edges <= 1000:
        raise ValueError("invalid edge limit")
    if budget is not None and not isinstance(budget, CumulativeBudget):
        raise ValueError("invalid budget")
    if aliases is not None and (not isinstance(aliases, ReviewedAliases) or
                                aliases.tenant_id != graph.tenant_id or aliases.snapshot_id != graph.snapshot_id):
        raise ValueError("aliases must belong to the same filtered snapshot")

    alias_support: dict[str, list[EvidenceSpan]] = {}

    def key(text: str) -> str:
        if aliases is None:
            return text
        resolution = aliases.resolve(text)
        if resolution.status is AliasResolutionStatus.APPROVED:
            alias_support.setdefault(resolution.canonical, []).extend(resolution.evidence)
            return resolution.canonical
        return text

    seed_set = {key(seed) for seed in seeds}
    node_keys = {node.node_id: key(node.text) for node in graph._nodes}
    queue = deque((group, 0) for group in dict.fromkeys(node_keys.values()) if group in seed_set)
    visited = {group for group, _ in queue}
    adjacency: dict[str, list[int]] = {}
    for index, edge in enumerate(graph._edges):
        source, target = node_keys[edge.source_id], node_keys[edge.target_id]
        adjacency.setdefault(source, []).append(index)
        if target != source:
            adjacency.setdefault(target, []).append(index)
    selected: set[int] = set()
    truncated = graph.truncated
    while queue:
        node_id, depth = queue.popleft()
        if budget is not None:
            budget.consume("iterations", 1)
            pending = sum(index not in selected for index in adjacency.get(node_id, ()))
            if depth < max_hops and len(selected) < max_edges and pending:
                budget.check_expansion(depth=depth + 1, fanout=pending)
        for index in adjacency.get(node_id, ()):
            if index in selected:
                continue
            if depth >= max_hops or len(selected) >= max_edges:
                truncated = True
                continue
            if budget is not None:
                budget.consume("candidates", 1)
            selected.add(index)
            edge = graph._edges[index]
            source, target = node_keys[edge.source_id], node_keys[edge.target_id]
            neighbor = target if source == node_id else source
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, depth + 1))
    if budget is not None:
        budget.check_deadline()
    evidence = tuple(dict.fromkeys(span for group in sorted(visited) for span in alias_support.get(group, ())))
    return InternalExpansion(graph, tuple(graph._edges[i] for i in sorted(selected)), truncated, evidence)
