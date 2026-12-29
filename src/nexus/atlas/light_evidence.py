"""Conservative source-span mapping for LightRAG's derived text chunks.

This module is not an authorization boundary. The caller must restrict the
input to a single already-authorized corpus and validate its revision mapping.
Matching a chunk establishes its location, not the truth of extracted claims.
"""
from __future__ import annotations

from hashlib import sha256
from dataclasses import dataclass
import json
from typing import Mapping

from nexus.core.models import EvidenceSpan
from nexus.ingestion.text import ParsedText, verify_span


def resolve_chunk_evidence(document: ParsedText, chunk_text: str) -> EvidenceSpan | None:
    """Resolve only an exact, unique chunk occurrence in the original revision.

    LightRAG may normalize or overlap chunks. Refusing a match when its text is
    absent or occurs more than once avoids inventing an offset. The caller must
    keep unresolved extractions as candidates without attributed evidence.
    """
    if not isinstance(document, ParsedText):
        raise TypeError("expected ParsedText")
    if sha256(document.text.encode("utf-8")).hexdigest() != document.content_sha256:
        return None
    if not isinstance(chunk_text, str) or not chunk_text.strip():
        return None
    start = document.text.find(chunk_text)
    if start < 0 or document.text.find(chunk_text, start + 1) >= 0:
        return None
    end = start + len(chunk_text)
    digest = sha256(chunk_text.encode("utf-8")).hexdigest()
    identity = json.dumps([document.revision_id, start, end, digest],
                          ensure_ascii=True, separators=(",", ":")).encode("ascii")
    span = EvidenceSpan(evidence_id=sha256(identity).hexdigest(),
                        document_revision_id=document.revision_id,
                        start=start, end=end, quote_sha256=digest)
    return span if verify_span(document, span) else None


def resolve_chunk_sources(
    chunks: Mapping[str, Mapping[str, object]],
    documents: Mapping[str, ParsedText],
) -> dict[str, EvidenceSpan | None]:
    """Map chunk IDs to evidence using explicit LightRAG document IDs.

    Only the documented chunk fields ``full_doc_id`` and ``content`` are
    considered. Missing or unknown document IDs are left unresolved, never
    matched across the rest of the corpus.
    """
    result: dict[str, EvidenceSpan | None] = {}
    for chunk_id, record in chunks.items():
        if not isinstance(chunk_id, str) or not isinstance(record, Mapping):
            raise ValueError("invalid LightRAG chunk record")
        document_id, content = record.get("full_doc_id"), record.get("content")
        document = documents.get(document_id) if isinstance(document_id, str) else None
        result[chunk_id] = (resolve_chunk_evidence(document, content)
                            if document is not None and isinstance(content, str) else None)
    return result


@dataclass(frozen=True, slots=True)
class ResolvedSources:
    """Source chunks for a candidate; missing IDs remain visible to callers."""

    evidence: tuple[EvidenceSpan, ...]
    unresolved_chunk_ids: tuple[str, ...]


def resolve_graph_sources(source_ids: str, chunks: Mapping[str, EvidenceSpan | None]) -> ResolvedSources:
    """Resolve the LightRAG 1.5.8 ``source_id`` field without guessing.

    A graph record's source list can itself be truncated by LightRAG; successful
    matches do not establish that all original support has been preserved.
    """
    if not isinstance(source_ids, str):
        raise ValueError("invalid LightRAG graph source IDs")
    ids = tuple(dict.fromkeys(item for item in source_ids.split("<SEP>") if item))
    evidence = tuple(chunks[item] for item in ids if isinstance(chunks.get(item), EvidenceSpan))
    unresolved = tuple(item for item in ids if not isinstance(chunks.get(item), EvidenceSpan))
    return ResolvedSources(evidence=evidence, unresolved_chunk_ids=unresolved)
