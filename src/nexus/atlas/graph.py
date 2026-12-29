"""Build an internal candidate graph from a trusted ingestion snapshot.

Not an access-controlled graph store. The result contains source-derived labels
and must never be returned to an untrusted user, traversed for a user, or used
for counts, ranking or visualization. A future adapter must enforce current
tenant/ACL on every node, edge and support before any such operation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json

from nexus.atlas.extraction import extract_requirements
from nexus.core.documents import verify_evidence_span
from nexus.core.models import EvidenceSpan
from nexus.ingestion.text import parse_utf8
from nexus.storage.snapshot import ImmutableSnapshot


@dataclass(frozen=True, slots=True, repr=False)
class _CandidateNode:
    node_id: str
    text: str


@dataclass(frozen=True, slots=True, repr=False)
class _CandidateEdge:
    source_id: str
    target_id: str
    evidence: EvidenceSpan
    relation_type: str = "REQUIRES"
    status: str = "candidate"
    origin: str = "explicit"


@dataclass(frozen=True, slots=True, repr=False)
class InternalCandidateGraph:
    """Host-only intermediate; neither a published Atlas nor a secure view.

    Contents are private by convention, not isolated from the host process.
    Nodes and edges have no independent authorization and cannot be exposed.
    """
    snapshot_id: str
    tenant_id: str
    _nodes: tuple[_CandidateNode, ...] = field(repr=False)
    _edges: tuple[_CandidateEdge, ...] = field(repr=False)
    truncated: bool
    sentences_examined: int


def _node_id(snapshot_id: str, label: str) -> str:
    identity = json.dumps(["nexus-atlas-node-v1", snapshot_id, label],
                          ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return sha256(identity).hexdigest()


def build_candidate_graph(snapshot: ImmutableSnapshot, *, max_sentences: int = 1000,
                          max_relations: int = 100) -> InternalCandidateGraph:
    """Extract a bounded internal graph from the actual revision texts.

    The caller must hold all snapshot records in an authorized ingestion
    context. Extraction only recognizes a narrow grammar and never validates
    semantic support. Exact label equality is the only form of identity; no
    aliases, process grouping, precedence, transitive edges or traversal are
    inferred. Budget exhaustion is explicitly represented as truncation.
    """
    if not isinstance(snapshot, ImmutableSnapshot):
        raise TypeError("snapshot must be ImmutableSnapshot")
    if type(max_sentences) is not int or not 1 <= max_sentences <= 10_000:
        raise ValueError("max_sentences must be between 1 and 10000")
    if type(max_relations) is not int or not 1 <= max_relations <= 1000:
        raise ValueError("max_relations must be between 1 and 1000")
    nodes: dict[str, _CandidateNode] = {}
    edges: list[_CandidateEdge] = []
    examined = 0
    truncated = False
    records = sorted(snapshot.records, key=lambda record: record.revision.revision_id)
    for record in records:
        if examined >= max_sentences or len(edges) >= max_relations:
            truncated = True
            break
        revision = record.revision
        parsed = parse_utf8(record.text.encode("utf-8"), revision_id=revision.revision_id)
        result = extract_requirements(parsed, max_sentences=max_sentences - examined,
                                      max_relations=max_relations - len(edges))
        examined += result.sentences_examined
        truncated = truncated or result.truncated
        for candidate in result.relations:
            verify_evidence_span(revision, record.text, candidate.evidence)
            source_id = _node_id(snapshot.snapshot_id, candidate.action)
            target_id = _node_id(snapshot.snapshot_id, candidate.prerequisite)
            nodes.setdefault(source_id, _CandidateNode(source_id, candidate.action))
            nodes.setdefault(target_id, _CandidateNode(target_id, candidate.prerequisite))
            edges.append(_CandidateEdge(source_id, target_id, candidate.evidence))
    return InternalCandidateGraph(snapshot.snapshot_id, snapshot.tenant_id,
                                  tuple(sorted(nodes.values(), key=lambda n: n.node_id)),
                                  tuple(edges), truncated, examined)
