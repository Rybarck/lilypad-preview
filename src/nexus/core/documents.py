"""Versioned document metadata and exact-text evidence validation.

The access scope is an opaque reference, not a permission or a credential.
Authorization and revocation must be enforced by trusted adapters before text is
read or these functions are called; these value objects are not a security boundary.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from hashlib import sha256
import re

from .models import EvidenceSpan, _text, _utc


def _digest(value: str, field: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError(f"{field} must be a lowercase SHA-256 hex digest")


def _hash_text(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    try:
        return sha256(text.encode("utf-8", errors="strict")).hexdigest()
    except UnicodeEncodeError as exc:
        raise ValueError("text must be encodable as UTF-8") from exc


@dataclass(frozen=True, slots=True)
class DocumentRevision:
    """Metadata for exact extracted text; identity is separate from revision.

    Effective interval is [effective_from, effective_to) in UTC. None denotes an
    unknown boundary, not an assertion that the document is always valid.
    The revision hash binds UTF-8 encoding of the exact extracted text. It is not
    a digest of the original binary, nor proof that a source is authoritative.
    """
    tenant_id: str
    document_id: str
    revision_id: str
    source_uri: str
    extracted_text_sha256: str
    access_scope_id: str
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in ("tenant_id", "document_id", "revision_id", "source_uri", "access_scope_id", "schema_version"):
            _text(name, getattr(self, name))
        _digest(self.extracted_text_sha256, "extracted_text_sha256")
        _utc("effective_from", self.effective_from)
        _utc("effective_to", self.effective_to)
        if self.effective_from is not None and self.effective_to is not None and self.effective_from >= self.effective_to:
            raise ValueError("effective_to must be later than effective_from")

    def verify_text(self, text: str) -> None:
        """Reject text whose UTF-8 hash does not match this revision."""
        if _hash_text(text) != self.extracted_text_sha256:
            raise ValueError("text does not match document revision digest")


class EffectiveStatus(str, Enum):
    EFFECTIVE = "effective"
    OUTSIDE_INTERVAL = "outside_interval"
    UNKNOWN = "unknown"


def effective_status(revision: DocumentRevision, as_of: datetime) -> EffectiveStatus:
    """Classify known UTC boundaries; missing boundaries are unknown, not open."""
    if not isinstance(revision, DocumentRevision) or not isinstance(as_of, datetime):
        raise ValueError("revision and UTC as_of are required")
    _utc("as_of", as_of)
    if ((revision.effective_from is not None and as_of < revision.effective_from) or
            (revision.effective_to is not None and as_of >= revision.effective_to)):
        return EffectiveStatus.OUTSIDE_INTERVAL
    if revision.effective_from is None or revision.effective_to is None:
        return EffectiveStatus.UNKNOWN
    return EffectiveStatus.EFFECTIVE


def verify_evidence_span(revision: DocumentRevision, text: str, span: EvidenceSpan) -> str:
    """Verify revision, full-text digest, bounds and quote digest; return quote.

    Uses Unicode code-point offsets and an exclusive end against exact extracted
    text. This verifies bytes and references, not authority, access, source
    authenticity, semantic support, or whether the document is effective.
    Caller must obtain text through an authorized store before invoking it.
    """
    if not isinstance(revision, DocumentRevision) or not isinstance(span, EvidenceSpan):
        raise ValueError("revision and span must be valid value objects")
    if span.document_revision_id != revision.revision_id:
        raise ValueError("span references a different document revision")
    revision.verify_text(text)
    if span.end > len(text):
        raise ValueError("span lies outside document revision text")
    quote = text[span.start:span.end]
    if _hash_text(quote) != span.quote_sha256:
        raise ValueError("span quote digest mismatch")
    return quote
