"""Ephemeral, turn-scoped attachment retrieval for a trusted local host.

This module does not authorize a user or provider. Attachment text and query
leave the process when the configured provider is remote. Use only sources
whose processing has been authorized; never use with protected workspaces.
The caller must discard the object at turn end and must not persist its text.
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Mapping, Protocol
from uuid import uuid4

from nexus.ai.retrieval import MAX_CHUNKS, EmbeddingProvider, SearchHit, SemanticIndex, LexicalIndex
from nexus.ingestion.text import ParsedText, parse_utf8

MAX_ATTACHMENTS = 3
MAX_ATTACHMENT_BYTES = 100_000
MAX_NAME_CHARS = 200
MAX_RESULTS = 20
RRF_CONSTANT = 60


class SearchIndex(Protocol):
    def search(self, query: str, provider: EmbeddingProvider, *, strategy: str = "hybrid",
               limit: int = 5) -> tuple[SearchHit, ...]: ...


class TemporaryAttachmentIndex:
    """Augment one turn's base search with a lazily embedded in-memory corpus.

    The base index remains unchanged; ephemeral revision IDs cannot collide with
    normal source IDs by construction convention, and collision detection fails
    closed if a base index nevertheless returns a matching evidence ID. Rank
    fusion uses both indices' top 20 hits, bounded independently of top-k.
    Neither a change of provider configuration nor revocation is managed here.
    """

    def __init__(self, base_index: SearchIndex, provider: EmbeddingProvider,
                 attachments: list[dict[str, str]], *, embedding_provider: EmbeddingProvider | None = None,
                 lexical: bool = False) -> None:
        if not callable(getattr(base_index, "search", None)) or not callable(getattr(provider, "embed", None)):
            raise ValueError("invalid index or embedding provider")
        if not isinstance(attachments, list) or len(attachments) > MAX_ATTACHMENTS:
            raise ValueError("invalid attachment count")
        documents: list[ParsedText] = []
        names: dict[str, str] = {}
        used_names: set[str] = set()
        total = 0
        chunks = 0
        for attachment in attachments:
            if not isinstance(attachment, dict) or set(attachment) != {"name", "text"}:
                raise ValueError("invalid attachment")
            name, text = attachment["name"], attachment["text"]
            if (not isinstance(name, str) or not name.strip() or len(name) > MAX_NAME_CHARS or
                    name in (".", "..") or "/" in name or "\\" in name or
                    any(ord(character) < 32 or ord(character) == 127 for character in name)):
                raise ValueError("invalid attachment name")
            if name in used_names:
                raise ValueError("duplicate attachment name")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("invalid attachment text")
            try:
                name.encode("utf-8", errors="strict")
                data = text.encode("utf-8", errors="strict")
            except UnicodeError as exc:
                raise ValueError("invalid UTF-8 attachment") from exc
            total += len(data)
            if total > MAX_ATTACHMENT_BYTES:
                raise ValueError("attachment byte limit exceeded")
            revision_id = "temporary:" + uuid4().hex
            parsed = parse_utf8(data, revision_id=revision_id, max_bytes=MAX_ATTACHMENT_BYTES,
                                max_chunk_chars=500, max_chunks=MAX_CHUNKS)
            chunks += len(parsed.chunks)
            if chunks > MAX_CHUNKS:
                raise ValueError("attachment chunk limit exceeded")
            used_names.add(name)
            names[revision_id] = name
            documents.append(parsed)
        self._base = base_index
        self._provider = provider
        self._embedding_provider = embedding_provider or provider
        self.strategy = "lexical" if lexical else "hybrid"
        self._documents = tuple(documents)
        self._index: SemanticIndex | LexicalIndex | None = None
        self._names = MappingProxyType(names)

    @property
    def names(self) -> Mapping[str, str]:
        """Ephemeral revision IDs and user-visible names; no source text."""
        return self._names

    def search(self, query: str, provider: EmbeddingProvider, *, strategy: str = "hybrid",
               limit: int = 5) -> tuple[SearchHit, ...]:
        """Search both corpora and fuse ranks without mutating the base index."""
        if provider is not self._provider:
            raise ValueError("provider must match the turn's embedding provider")
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            raise ValueError("invalid query")
        if strategy not in ("dense", "hybrid", "lexical") or type(limit) is not int or not 1 <= limit <= MAX_RESULTS:
            raise ValueError("invalid search strategy or limit")
        if not self._documents:
            return self._base.search(query, provider, strategy=strategy, limit=limit)
        base_hits = self._base.search(query, provider, strategy=strategy, limit=MAX_RESULTS)
        if self._index is None:
            self._index = (LexicalIndex.build(self._documents) if self.strategy == "lexical"
                           else SemanticIndex.build(self._documents, self._embedding_provider))
        temporary_hits = self._index.search(query, self._embedding_provider, strategy=strategy, limit=MAX_RESULTS)
        by_id: dict[str, SearchHit] = {}
        scores: dict[str, float] = {}
        for ranking in (base_hits, temporary_hits):
            seen: set[str] = set()
            for rank, hit in enumerate(ranking, 1):
                if not isinstance(hit, SearchHit) or hit.evidence.evidence_id in seen:
                    raise ValueError("invalid or duplicate search hit")
                key = hit.evidence.evidence_id
                if key in by_id:
                    raise ValueError("colliding evidence IDs across corpora")
                seen.add(key)
                by_id[key] = hit
                scores[key] = 1 / (RRF_CONSTANT + rank)
        ordered = sorted(by_id, key=lambda key: (-scores[key],
                         by_id[key].evidence.document_revision_id, by_id[key].evidence.start, key))[:limit]
        return tuple(SearchHit(by_id[key].evidence, by_id[key].text, scores[key],
                               by_id[key].dense_score, by_id[key].lexical_score) for key in ordered)
