"""Bounded evidence expansion over the graph displayed by the local Atlas."""
from __future__ import annotations

import re
import unicodedata

from nexus.ai.retrieval import SearchHit
from nexus.core.models import EvidenceSpan
from nexus.ingestion.text import verify_span
from nexus.local_lab import Document

_GRAPH_STOPWORDS = frozenset({
    "a", "ao", "as", "com", "da", "das", "de", "do", "dos", "e", "em", "essa", "esse", "esta", "este",
    "for", "from", "is", "na", "nas", "no", "nos", "o", "os", "para", "por", "qual", "que", "the", "to",
    "um", "uma", "where", "who", "which", "what", "when", "works", "work", "trabalha", "trabalhar", "trabalho",
    "onde", "quem", "como", "fica", "atua", "atuar", "at", "does", "do", "in", "on", "at", "of", "and",
})


def _terms(value: str) -> set[str]:
    folded = unicodedata.normalize("NFKD", value.casefold())
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return {word for word in re.findall(r"[^\W_]+", plain) if len(word) > 1 and word not in _GRAPH_STOPWORDS}


def _query_entity_nodes(nodes: dict[str, dict], query: str) -> tuple[str, ...]:
    query_terms = _terms(query)
    if not query_terms:
        return ()
    minimum = 1 if len(query_terms) <= 1 else 2
    matches = []
    for key, row in nodes.items():
        searchable = _terms(" ".join((key, str(row.get("label", "")), str(row.get("description", "")))))
        overlap = len(query_terms & searchable)
        if overlap >= minimum:
            matches.append((-overlap, key))
    return tuple(key for _, key in sorted(matches)[:10])


def expand_hits(hits: tuple[SearchHit, ...], graph: dict, documents: list[Document], *, limit: int,
                references: object = None, query: str = "") -> tuple[tuple[SearchHit, ...], tuple[dict, ...]]:
    """Add verified source spans reachable from seed spans or matching entities.

    Entity labels/descriptions help find graph nodes, but only original verified
    source spans are returned as answer evidence. Graph associations remain
    navigation candidates, not statements of fact. This supports only the
    small local, fully authorized corpus.
    """
    if not 1 <= limit <= 20 or not isinstance(graph, dict):
        return hits[:limit], ()
    by_revision = {doc.parsed.revision_id: doc.parsed for doc in documents}

    def spans(row: dict) -> list[EvidenceSpan]:
        result = []
        for raw in row.get("evidence", []):
            try:
                span = EvidenceSpan(**raw)
                parsed = by_revision.get(span.document_revision_id)
                if parsed is not None and verify_span(parsed, span):
                    result.append(span)
            except (TypeError, ValueError):
                continue
        return result

    nodes = {row["id"]: row for row in graph.get("nodes", []) if isinstance(row, dict) and isinstance(row.get("id"), str)}
    edges = [row for row in graph.get("edges", []) if isinstance(row, dict)]
    direct_nodes = tuple(key for key in _query_entity_nodes(nodes, query) if spans(nodes[key]))
    seeds = hits[:max(0, limit - min(len(direct_nodes), limit))] if direct_nodes else hits[:max(1, limit - 2)]
    def overlaps(span: EvidenceSpan, hit: SearchHit) -> bool:
        seed = hit.evidence
        return (seed.document_revision_id == span.document_revision_id and span.start < seed.end and seed.start < span.end)
    start = {key for key, row in nodes.items() if any(overlaps(s, hit) for s in spans(row) for hit in seeds)}
    start.update(direct_nodes)
    candidates = []
    for key in direct_nodes:
        candidates.append((key, key, nodes[key]))
    for key in sorted(start - set(direct_nodes)):
        candidates.append((key, key, nodes[key]))
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        if source in start and target in nodes:
            candidates.extend(((source, target, edge), (source, target, nodes[target])))
        if target in start and source in nodes:
            candidates.extend(((target, source, edge), (target, source, nodes[source])))
    chosen = list(seeds)
    if len(chosen) >= limit:
        return tuple(chosen), ()
    seen = {hit.evidence.evidence_id for hit in chosen}
    paths = []
    for source, target, row in candidates:
        for span in spans(row):
            if span.evidence_id in seen or any(overlaps(span, hit) for hit in chosen):
                continue
            parsed = by_revision[span.document_revision_id]
            chosen.append(SearchHit(span, parsed.text[span.start:span.end], 0.0, 0.0, 0.0))
            seen.add(span.evidence_id)
            paths.append({"source": source, "target": target, "evidence_id": span.evidence_id})
            if len(chosen) >= limit:
                return tuple(chosen), tuple(paths)
    if references is not None:
        by_id = {doc.node_id: doc for doc in documents}
        seed_ids = {doc.node_id for doc in documents for hit in seeds if doc.parsed.revision_id == hit.evidence.document_revision_id}
        for source in sorted(seed_ids):
            targets = set(references.resolved_links.get(source, ())) | set(references.backlinks.get(source, ()))
            for target in sorted(targets):
                doc = by_id.get(target)
                if doc is None:
                    continue
                for chunk in doc.parsed.chunks:
                    if not chunk.text.strip() or not verify_span(doc.parsed, chunk.evidence) or any(overlaps(chunk.evidence, hit) for hit in chosen):
                        continue
                    chosen.append(SearchHit(chunk.evidence, chunk.text, 0.0, 0.0, 0.0))
                    paths.append({"source": source, "target": target, "evidence_id": chunk.evidence.evidence_id})
                    if len(chosen) >= limit:
                        return tuple(chosen), tuple(paths)
                    break
    for hit in hits:
        if len(chosen) >= limit:
            break
        if hit.evidence.evidence_id not in seen:
            chosen.append(hit)
            seen.add(hit.evidence.evidence_id)
    return tuple(chosen), tuple(paths)
