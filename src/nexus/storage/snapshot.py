"""Immutable validated text snapshots for a trusted ingestion context.

These objects expose their contents to their holder and do not perform any
authorization, revocation, publication, persistence, or process isolation.
Never return them directly to an untrusted client; current policy must be
enforced independently of the snapshot, including on historical reads.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json

from nexus.core.documents import DocumentRevision

MAX_DOCUMENTS = 1000
MAX_DOCUMENT_BYTES = 5_000_000
MAX_SNAPSHOT_BYTES = 10_000_000
MAX_METADATA_CHARS = 4096


@dataclass(frozen=True, slots=True)
class SnapshotRecord:
    """Exact extracted text and its validated immutable revision metadata."""

    revision: DocumentRevision
    text: str

    def __post_init__(self) -> None:
        if not isinstance(self.revision, DocumentRevision):
            raise ValueError("revision must be a DocumentRevision")
        if not isinstance(self.text, str):
            raise ValueError("text must be a string")
        try:
            size = len(self.text.encode("utf-8", errors="strict"))
        except UnicodeEncodeError as exc:
            raise ValueError("text must be valid UTF-8") from exc
        if size > MAX_DOCUMENT_BYTES:
            raise ValueError("document exceeds snapshot document limit")
        self.revision.verify_text(self.text)


@dataclass(frozen=True, slots=True)
class ImmutableSnapshot:
    """Bounded, single-tenant manifest with one revision per logical document.

    One revision per document avoids silently choosing between versions; multiple
    versions and effective-date selection require a later explicit contract.
    The deterministic ID binds tenant and all revision metadata. Content is bound
    through the validated full-text digest. Ordering of input records is irrelevant.
    Empty snapshots are valid. This is not an authorization mechanism.
    """

    tenant_id: str
    records: tuple[SnapshotRecord, ...]
    snapshot_id: str = field(init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.tenant_id, str) or not self.tenant_id.strip() or len(self.tenant_id) > MAX_METADATA_CHARS:
            raise ValueError("tenant_id must be a non-empty string")
        if not isinstance(self.records, tuple) or any(not isinstance(record, SnapshotRecord) for record in self.records):
            raise ValueError("records must be a tuple of SnapshotRecord")
        if len(self.records) > MAX_DOCUMENTS:
            raise ValueError("too many snapshot documents")
        revision_ids: set[str] = set()
        document_ids: set[str] = set()
        size = 0
        manifest = []
        for record in self.records:
            revision = record.revision
            if any(len(getattr(revision, name)) > MAX_METADATA_CHARS for name in
                   ("tenant_id", "document_id", "revision_id", "source_uri", "access_scope_id", "schema_version")):
                raise ValueError("revision metadata exceeds snapshot limit")
            if revision.tenant_id != self.tenant_id:
                raise ValueError("snapshot tenant mismatch")
            if revision.revision_id in revision_ids or revision.document_id in document_ids:
                raise ValueError("duplicate revision or logical document")
            revision_ids.add(revision.revision_id)
            document_ids.add(revision.document_id)
            # Verify again to avoid accepting a corrupted externally constructed record.
            revision.verify_text(record.text)
            size += len(record.text.encode("utf-8"))
            if size > MAX_SNAPSHOT_BYTES:
                raise ValueError("snapshot exceeds byte limit")
            manifest.append({"tenant_id": revision.tenant_id, "document_id": revision.document_id,
                             "revision_id": revision.revision_id, "source_uri": revision.source_uri,
                             "extracted_text_sha256": revision.extracted_text_sha256,
                             "access_scope_id": revision.access_scope_id,
                             "effective_from": revision.effective_from.isoformat() if revision.effective_from else None,
                             "effective_to": revision.effective_to.isoformat() if revision.effective_to else None,
                             "schema_version": revision.schema_version})
        payload = {"format": "nexus-text-snapshot-v1", "tenant_id": self.tenant_id,
                   "revisions": sorted(manifest, key=lambda item: item["revision_id"])}
        encoded = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")
        object.__setattr__(self, "snapshot_id", sha256(encoded).hexdigest())
