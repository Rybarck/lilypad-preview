"""Validated visual data built only from retrieved requirement candidates."""
from __future__ import annotations

from dataclasses import dataclass

from nexus.conversation.tools import CandidateRequirementHit


@dataclass(frozen=True, slots=True)
class VisualNode:
    id: str
    label: str


@dataclass(frozen=True, slots=True)
class VisualEdge:
    source: str
    target: str
    relation: str
    evidence_id: str


@dataclass(frozen=True, slots=True)
class DependencyVisual:
    """Candidate edges; direction is action -> prerequisite, not step order."""
    type: str
    nodes: tuple[VisualNode, ...]
    edges: tuple[VisualEdge, ...]

    def __post_init__(self) -> None:
        if (self.type != "candidate_dependencies" or not isinstance(self.edges, tuple) or
                not isinstance(self.nodes, tuple) or not 1 <= len(self.edges) <= 5 or not 1 <= len(self.nodes) <= 10 or
                any(not isinstance(node, VisualNode) for node in self.nodes) or
                any(not isinstance(edge, VisualEdge) for edge in self.edges)):
            raise ValueError("invalid dependency visual")
        for node in self.nodes:
            if (not isinstance(node.id, str) or not node.id or len(node.id) > 32 or
                    not isinstance(node.label, str) or not node.label.strip() or len(node.label) > 512):
                raise ValueError("invalid visual node")
        ids = {node.id for node in self.nodes}
        if len(ids) != len(self.nodes):
            raise ValueError("duplicate node")
        for edge in self.edges:
            if (not isinstance(edge.source, str) or not isinstance(edge.target, str) or
                    edge.source not in ids or edge.target not in ids or edge.relation != "REQUIRES" or
                    not isinstance(edge.evidence_id, str) or not edge.evidence_id or len(edge.evidence_id) > 512):
                raise ValueError("invalid visual edge")


def candidate_dependency_visual(hits: tuple) -> tuple[DependencyVisual, ...]:
    """Create only edges directly backed by retrieved candidate spans."""
    selected = [hit for hit in hits if isinstance(hit, CandidateRequirementHit)]
    if not selected:
        return ()
    if len(selected) > 5:
        raise ValueError("too many candidates for visual")
    labels: dict[str, str] = {}
    edges = []
    for hit in selected:
        for label in (hit.action, hit.prerequisite):
            if label not in labels:
                labels[label] = f"n{len(labels)}"
        edges.append(VisualEdge(labels[hit.action], labels[hit.prerequisite], "REQUIRES", hit.evidence.evidence_id))
    nodes = tuple(VisualNode(ident, label) for label, ident in labels.items())
    return (DependencyVisual("candidate_dependencies", nodes, tuple(edges)),)
