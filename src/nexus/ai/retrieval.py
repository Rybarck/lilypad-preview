"""Bounded in-memory dense and hybrid retrieval for pre-authorized text.

The host must authorize the *entire* corpus before building this index and must
not use it with protected data: this module does not enforce tenant isolation,
revocation, or publication. Embeddings may disclose the input to the provider.
All scores measure similarity, not evidence support or procedural completeness.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import math
import re
from typing import Protocol, Sequence

from nexus.core.models import EvidenceSpan
from nexus.ingestion.text import ParsedText, verify_span

MAX_DOCUMENTS = 20
MAX_CHUNKS = 512
MAX_TOTAL_BYTES = 1_000_000
MAX_DIMENSIONS = 4096
BATCH_SIZE = 32
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


@dataclass(frozen=True, slots=True)
class SearchHit:
    evidence: EvidenceSpan
    text: str
    score: float
    dense_score: float
    lexical_score: float


@dataclass(frozen=True, slots=True, repr=False)
class _IndexedChunk:
    evidence: EvidenceSpan
    text: str
    vector: tuple[float, ...]
    terms: Counter[str]
    length: int


def _vectors(value: object, expected: int, dimension: int | None) -> tuple[list[tuple[float, ...]], int]:
    if not isinstance(value, list) or len(value) != expected:
        raise ValueError("embedding provider returned an unexpected number of vectors")
    normalized: list[tuple[float, ...]] = []
    for vector in value:
        if not isinstance(vector, (list, tuple)) or not 1 <= len(vector) <= MAX_DIMENSIONS:
            raise ValueError("embedding vector has invalid dimensions")
        if dimension is None:
            dimension = len(vector)
        if len(vector) != dimension:
            raise ValueError("embedding vectors have inconsistent dimensions")
        try:
            if any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in vector):
                raise ValueError("embedding values must be numeric")
            values = tuple(float(n) for n in vector)
            norm = math.hypot(*values)
        except (OverflowError, TypeError) as exc:
            raise ValueError("embedding values must be finite") from exc
        if not all(math.isfinite(n) for n in values) or not math.isfinite(norm) or not norm:
            raise ValueError("embedding vector must have finite values and nonzero norm")
        normalized.append(tuple(n / norm for n in values))
    if dimension is None:
        raise ValueError("embedding dimension is unavailable")
    return normalized, dimension


class SemanticIndex:
    """In-memory index bound to one provider instance and immutable source spans.

    No ACL, persistence, model version tracking or remote-call budget is provided.
    Provider configuration must not change after index construction. Use only
    synthetic or non-sensitive corpus whose use with that provider is authorized.
    """

    def __init__(self, chunks: tuple[_IndexedChunk, ...], provider: EmbeddingProvider,
                 dimension: int | None) -> None:
        self._chunks = chunks
        self._provider = provider
        self._dimension = dimension
        self._embedding_model = getattr(provider, "embedding_model", None)

    @classmethod
    def build(cls, documents: Sequence[ParsedText], provider: EmbeddingProvider) -> SemanticIndex:
        """Embed verified parsed chunks in bounded batches and retain them in memory."""
        if not isinstance(documents, (tuple, list)) or len(documents) > MAX_DOCUMENTS:
            raise ValueError("invalid document count")
        if not callable(getattr(provider, "embed", None)):
            raise ValueError("embedding provider is required")
        seen_revisions: set[str] = set()
        source_chunks = []
        total_bytes = 0
        for document in documents:
            if not isinstance(document, ParsedText) or document.revision_id in seen_revisions:
                raise ValueError("invalid or duplicate document revision")
            seen_revisions.add(document.revision_id)
            data = document.text.encode("utf-8", errors="strict")
            total_bytes += len(data)
            if total_bytes > MAX_TOTAL_BYTES or sha256(data).hexdigest() != document.content_sha256:
                raise ValueError("invalid document digest or corpus byte limit exceeded")
            offset = 0
            for chunk in document.chunks:
                span = chunk.evidence
                if (span.start != offset or chunk.text != document.text[span.start:span.end] or
                        not verify_span(document, span)):
                    raise ValueError("invalid chunk evidence")
                offset = span.end
                if chunk.text.strip():
                    source_chunks.append(chunk)
                    if len(source_chunks) > MAX_CHUNKS:
                        raise ValueError("corpus chunk limit exceeded")
            if offset != len(document.text):
                raise ValueError("chunks do not cover the document")
        vectors: list[tuple[float, ...]] = []
        dimension: int | None = None
        for start in range(0, len(source_chunks), BATCH_SIZE):
            batch = source_chunks[start:start + BATCH_SIZE]
            normalized, dimension = _vectors(provider.embed([chunk.text for chunk in batch]), len(batch), dimension)
            vectors.extend(normalized)
        chunks = []
        for chunk, vector in zip(source_chunks, vectors):
            terms = Counter(_TOKEN.findall(chunk.text.casefold()))
            chunks.append(_IndexedChunk(chunk.evidence, chunk.text, vector, terms, sum(terms.values())))
        return cls(tuple(chunks), provider, dimension)

    def search(self, query: str, provider: EmbeddingProvider, *, strategy: str = "hybrid",
               limit: int = 5) -> tuple[SearchHit, ...]:
        """Search by cosine (`dense`) or BM25 + cosine ranks (`hybrid` RRF k=60).

        Dense search ranks every indexed chunk, even for unrelated queries; the
        result does not imply an answer exists. Hybrid gives lexical rank only
        to chunks with matching terms, but dense candidates remain eligible.
        """
        if provider is not self._provider:
            raise ValueError("query must use the index embedding provider")
        if getattr(provider, "embedding_model", None) != self._embedding_model:
            raise ValueError("embedding model changed; rebuild the index")
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            raise ValueError("invalid query")
        if strategy not in ("dense", "hybrid") or type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("invalid search strategy or limit")
        if not self._chunks:
            return ()
        vectors, _ = _vectors(provider.embed([query]), 1, self._dimension)
        query_vector = vectors[0]
        dense = [sum(a * b for a, b in zip(query_vector, chunk.vector)) for chunk in self._chunks]
        query_terms = set(_TOKEN.findall(query.casefold()))
        count = len(self._chunks)
        average = sum(chunk.length for chunk in self._chunks) / count
        frequencies = Counter(term for chunk in self._chunks for term in query_terms if term in chunk.terms)
        lexical = []
        for chunk in self._chunks:
            score = 0.0
            if average:
                for term in sorted(query_terms & chunk.terms.keys()):
                    frequency = chunk.terms[term]
                    score += (math.log(1 + (count - frequencies[term] + 0.5) / (frequencies[term] + 0.5)) *
                              frequency * 2.2 / (frequency + 1.2 * (0.25 + 0.75 * chunk.length / average)))
            lexical.append(score)
        def tie(i: int) -> tuple[str, int, str]:
            span = self._chunks[i].evidence
            return span.document_revision_id, span.start, span.evidence_id
        dense_order = sorted(range(count), key=lambda i: (-dense[i], *tie(i)))
        lexical_order = sorted((i for i in range(count) if lexical[i] > 0), key=lambda i: (-lexical[i], *tie(i)))
        scores = [0.0] * count
        if strategy == "dense":
            scores = dense[:]
        else:
            for ranking in (dense_order, lexical_order):
                for rank, index in enumerate(ranking, 1):
                    scores[index] += 1 / (60 + rank)
        ordered = sorted(range(count), key=lambda i: (-scores[i], *tie(i)))[:limit]
        return tuple(SearchHit(self._chunks[i].evidence, self._chunks[i].text, scores[i], dense[i], lexical[i])
                     for i in ordered)


class LexicalIndex:
    """Bounded BM25 index for generation providers without an embedder.

    The index makes no semantic-similarity claim. It is a valid fallback when
    generation and embedding providers are configured independently and no
    embedding service is available.
    """

    strategy = "lexical"

    def __init__(self, chunks: tuple[_IndexedChunk, ...]) -> None:
        self._chunks = chunks

    @classmethod
    def build(cls, documents: Sequence[ParsedText]) -> LexicalIndex:
        if not isinstance(documents, (tuple, list)) or len(documents) > MAX_DOCUMENTS:
            raise ValueError("invalid document count")
        seen_revisions: set[str] = set()
        chunks = []
        total_bytes = 0
        for document in documents:
            if not isinstance(document, ParsedText) or document.revision_id in seen_revisions:
                raise ValueError("invalid or duplicate document revision")
            seen_revisions.add(document.revision_id)
            data = document.text.encode("utf-8", errors="strict")
            total_bytes += len(data)
            if total_bytes > MAX_TOTAL_BYTES or sha256(data).hexdigest() != document.content_sha256:
                raise ValueError("invalid document digest or corpus byte limit exceeded")
            offset = 0
            for chunk in document.chunks:
                span = chunk.evidence
                if (span.start != offset or chunk.text != document.text[span.start:span.end] or
                        not verify_span(document, span)):
                    raise ValueError("invalid chunk evidence")
                offset = span.end
                if chunk.text.strip():
                    terms = Counter(_TOKEN.findall(chunk.text.casefold()))
                    chunks.append(_IndexedChunk(span, chunk.text, (), terms, sum(terms.values())))
                    if len(chunks) > MAX_CHUNKS:
                        raise ValueError("corpus chunk limit exceeded")
            if offset != len(document.text):
                raise ValueError("chunks do not cover the document")
        return cls(tuple(chunks))

    def search(self, query: str, provider: object = None, *, strategy: str = "lexical",
               limit: int = 5) -> tuple[SearchHit, ...]:
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            raise ValueError("invalid query")
        if strategy not in ("lexical", "hybrid") or type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("invalid lexical search strategy or limit")
        if not self._chunks:
            return ()
        ranked = self._rank(query)
        return tuple(hit for hit in ranked if hit.score > 0)[:limit]

    def _rank(self, query: str) -> tuple[SearchHit, ...]:
        """Rank every indexed chunk, including zero-score chunks for audit."""
        if not self._chunks:
            return ()
        query_terms = set(_TOKEN.findall(query.casefold()))
        count = len(self._chunks)
        average = sum(chunk.length for chunk in self._chunks) / count
        frequencies = Counter(term for chunk in self._chunks for term in query_terms if term in chunk.terms)
        scores = []
        for chunk in self._chunks:
            score = 0.0
            if average:
                for term in sorted(query_terms & chunk.terms.keys()):
                    frequency = chunk.terms[term]
                    score += (math.log(1 + (count - frequencies[term] + 0.5) / (frequencies[term] + 0.5)) *
                              frequency * 2.2 /
                              (frequency + 1.2 * (0.25 + 0.75 * chunk.length / average)))
            scores.append(score)

        def tie(index: int) -> tuple[str, int, str]:
            span = self._chunks[index].evidence
            return span.document_revision_id, span.start, span.evidence_id

        ordered = sorted(range(count), key=lambda i: (-scores[i], *tie(i)))
        return tuple(SearchHit(self._chunks[i].evidence, self._chunks[i].text,
                               scores[i], 0.0, scores[i]) for i in ordered)
