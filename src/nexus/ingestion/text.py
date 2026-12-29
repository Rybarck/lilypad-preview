"""Pure UTF-8 parsing helpers; these functions provide no authorization.

Call only inside a trusted ingestion boundary after authorizing the source.
Input is data, never code or instructions. Offsets are Unicode code points in
exact UTF-8 decoded content and half-open; no newline conversion or normalization.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json

from nexus.core.models import EvidenceSpan


@dataclass(frozen=True, slots=True)
class TextChunk:
    text: str
    evidence: EvidenceSpan


@dataclass(frozen=True, slots=True)
class ParsedText:
    revision_id: str
    text: str
    content_sha256: str
    chunks: tuple[TextChunk, ...]


def parse_utf8(data: bytes, *, revision_id: str, max_bytes: int = 5_000_000,
               max_chunk_chars: int = 1_000, max_chunks: int = 10_000) -> ParsedText:
    """Decode bytes and split into deterministic adjacent, non-overlapping spans.

    Prefers a newline or whitespace boundary inside each window. Very long words
    are split at the limit. All characters (including BOM, whitespace and CRLF)
    are retained exactly. The byte limit is checked before decoding. No files,
    document metadata, authorization, entity extraction or indexes are handled.
    `revision_id` must identify one immutable textual revision in the host.
    Raises ValueError instead of returning a partial result if the chunk limit is
    reached; the caller may deliberately select a different limit or chunk size.
    """
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    if not isinstance(revision_id, str) or not revision_id.strip():
        raise ValueError("revision_id must be a non-empty string")
    if type(max_bytes) is not int or max_bytes < 0:
        raise ValueError("max_bytes must be a non-negative integer")
    if type(max_chunk_chars) is not int or max_chunk_chars <= 0:
        raise ValueError("max_chunk_chars must be a positive integer")
    if type(max_chunks) is not int or max_chunks <= 0:
        raise ValueError("max_chunks must be a positive integer")
    if len(data) > max_bytes:
        raise ValueError("input exceeds max_bytes")
    text = data.decode("utf-8", errors="strict")
    chunks: list[TextChunk] = []
    start = 0
    while start < len(text):
        if len(chunks) >= max_chunks:
            raise ValueError("input exceeds max_chunks")
        end = min(start + max_chunk_chars, len(text))
        if end < len(text):
            # Select the last newline first; otherwise the last whitespace.
            boundary = text.rfind("\n", start, end)
            if boundary < start:
                boundary = next((i for i in range(end - 1, start, -1)
                                 if text[i].isspace()), -1)
            if boundary >= start:
                end = boundary + 1
        quote = text[start:end]
        quote_hash = sha256(quote.encode("utf-8")).hexdigest()
        identity = json.dumps([revision_id, start, end, quote_hash], ensure_ascii=True,
                              separators=(",", ":")).encode("ascii")
        span = EvidenceSpan(evidence_id=sha256(identity).hexdigest(),
                            document_revision_id=revision_id, start=start, end=end,
                            quote_sha256=quote_hash)
        chunks.append(TextChunk(text=quote, evidence=span))
        start = end
    return ParsedText(revision_id=revision_id, text=text,
                      content_sha256=sha256(data).hexdigest(), chunks=tuple(chunks))


def verify_span(parsed: ParsedText, span: EvidenceSpan) -> bool:
    """Verify a span's revision, bounds and digest against this exact text.

    This checks bytes and offsets only; it does not prove semantic support,
    source authenticity or permission to disclose the content.
    """
    if not isinstance(parsed, ParsedText) or not isinstance(span, EvidenceSpan):
        raise TypeError("expected ParsedText and EvidenceSpan")
    if span.document_revision_id != parsed.revision_id or span.end > len(parsed.text):
        return False
    return sha256(parsed.text[span.start:span.end].encode("utf-8")).hexdigest() == span.quote_sha256
