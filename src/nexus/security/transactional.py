"""Experimental in-process authority and *internal* evidence outbox.

All methods are for a trusted host. Commit to this outbox is not disclosure to
the recipient and cannot safely authorize later network delivery. In particular,
a delivery adapter needs its own revocation-coordinated publication mechanism.
This implementation does not authenticate, persist, or isolate processes.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
import json
from threading import Lock
import re

from nexus.core.documents import DocumentRevision, EffectiveStatus, effective_status, verify_evidence_span
from nexus.core.budget import CumulativeBudget
from nexus.core.models import EvidenceBundle, EvidenceSpan, _utc
from nexus.storage.snapshot import ImmutableSnapshot
from nexus.ingestion.text import parse_utf8
from nexus.atlas.graph import build_candidate_graph
from nexus.atlas.navigation import InternalExpansion, expand_internal
from nexus.atlas.aliases import AliasReview, ReviewedAliases
from nexus.process.conflicts import ConflictExtraction, detect_literal_conflicts
from nexus.process.conditional_extraction import ConditionalExtraction, extract_conditional_requirements

MAX_SESSIONS = 1000
MAX_GRANTS = 10_000
MAX_SOURCES = 1000
MAX_OUTBOX = 1000
MAX_QUOTE_CHARS = 10_000
MAX_BUNDLE_SPANS = 20
MAX_BUNDLE_CHARS = 50_000
MAX_SEARCH_CHUNKS = 10_000
MAX_LOCAL_RECIPIENTS = 1000
MAX_LOCAL_DELIVERIES = 100
MAX_LOCAL_PAYLOAD_BYTES = 200_000
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True, slots=True, repr=False)
class InternalSearchHit:
    """Host-only result; possession does not authorize external disclosure."""
    span: EvidenceSpan
    quote: str
    score: int


@dataclass(frozen=True, slots=True, repr=False)
class InternalEvidence:
    """Verified quote for a trusted host; not an authorization to disclose."""
    span: EvidenceSpan
    quote: str


@dataclass(frozen=True, slots=True, repr=False)
class LocalDelivery:
    """Already disclosed to an in-process recipient; not a network response."""
    bundle: EvidenceBundle
    evidence: tuple[InternalEvidence, ...]


class LocalRecipient:
    """Recipient-held capability inside one trusted Python process only."""
    __slots__ = ("_authority", "_tenant", "_subject", "_messages")

    def __init__(self, authority: object, tenant: str, subject: str) -> None:
        self._authority = authority
        self._tenant = tenant
        self._subject = subject
        self._messages: tuple[LocalDelivery, ...] = ()

    def received(self) -> tuple[LocalDelivery, ...]:
        """Read disclosures already committed to this capability."""
        with self._authority._lock:
            return self._messages


def _id(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 512


@dataclass(frozen=True, slots=True, eq=False, repr=False)
class _Session:
    tenant: str
    subject: str
    recipient: str
    epoch: int


@dataclass(frozen=True, slots=True)
class EvidenceEnvelope:
    """Internal immutable record; possession is not authorization to disclose."""
    sequence: int
    tenant: str
    recipient: str
    snapshot_id: str
    span: EvidenceSpan
    quote: str


class MemoryEvidenceAuthority:
    """One lock serializes all policy/source mutations and internal commits.

    Only snapshots and callers from the trusted host are supported. The epoch
    invalidates *all* sessions on any effective policy or source change, even
    if a value changes back. Unbounded reissuance and writes are rejected.
    """
    def __init__(self, snapshot: ImmutableSnapshot) -> None:
        if not isinstance(snapshot, ImmutableSnapshot):
            raise ValueError("expected trusted snapshot")
        self._snapshot = snapshot
        self._records = {r.revision.revision_id: r for r in snapshot.records}
        self._lock = Lock()
        self._epoch = 0
        self._sessions: set[_Session] = set()
        self._grants: set[tuple[str, str, str]] = set()
        self._sources: dict[tuple[str, str], str] = {}
        self._outbox: list[EvidenceEnvelope] = []
        self._local_recipients: set[LocalRecipient] = set()
        self._local_sessions: dict[_Session, LocalRecipient] = {}

    def _changed(self) -> None:
        self._epoch += 1
        self._sessions.clear()
        self._local_sessions.clear()

    def grant(self, tenant: str, subject: str, scope: str) -> None:
        if not all(_id(x) for x in (tenant, subject, scope)):
            raise ValueError("invalid identifier")
        with self._lock:
            key = (tenant, subject, scope)
            if key not in self._grants:
                if len(self._grants) >= MAX_GRANTS:
                    raise ValueError("grant limit reached")
                self._grants.add(key)
                self._changed()

    def revoke(self, tenant: str, subject: str, scope: str) -> None:
        if not all(_id(x) for x in (tenant, subject, scope)):
            raise ValueError("invalid identifier")
        with self._lock:
            key = (tenant, subject, scope)
            if key in self._grants:
                self._grants.remove(key)
                self._changed()

    def set_scope(self, tenant: str, document: str, scope: str) -> None:
        if not all(_id(x) for x in (tenant, document, scope)):
            raise ValueError("invalid identifier")
        with self._lock:
            key = (tenant, document)
            if self._sources.get(key) != scope:
                if key not in self._sources and len(self._sources) >= MAX_SOURCES:
                    raise ValueError("source limit reached")
                self._sources[key] = scope
                self._changed()

    def remove_source(self, tenant: str, document: str) -> None:
        if not all(_id(x) for x in (tenant, document)):
            raise ValueError("invalid identifier")
        with self._lock:
            key = (tenant, document)
            if key in self._sources:
                del self._sources[key]
                self._changed()

    def issue_session(self, tenant: str, subject: str, recipient: str) -> object:
        """Trusted host binds already-authenticated recipient, not user input."""
        if not all(_id(x) for x in (tenant, subject, recipient)):
            raise ValueError("invalid identifier")
        with self._lock:
            if len(self._sessions) >= MAX_SESSIONS:
                raise ValueError("session limit reached")
            session = _Session(tenant, subject, recipient, self._epoch)
            self._sessions.add(session)
            return session

    def create_local_recipient(self, tenant: str, subject: str) -> LocalRecipient:
        """Trusted host binds a capability to an already authenticated identity."""
        if not all(_id(x) for x in (tenant, subject)) or tenant != self._snapshot.tenant_id:
            raise ValueError("invalid recipient")
        with self._lock:
            if len(self._local_recipients) >= MAX_LOCAL_RECIPIENTS:
                raise ValueError("recipient limit reached")
            recipient = LocalRecipient(self, tenant, subject)
            self._local_recipients.add(recipient)
            return recipient

    def issue_local_delivery_session(self, recipient: LocalRecipient) -> object:
        """Trusted host issues a session bound to its recipient capability."""
        with self._lock:
            if type(recipient) is not LocalRecipient or recipient not in self._local_recipients:
                raise PermissionError("access denied")
            if len(self._sessions) >= MAX_SESSIONS:
                raise ValueError("session limit reached")
            session = _Session(recipient._tenant, recipient._subject, "local-capability", self._epoch)
            self._sessions.add(session)
            self._local_sessions[session] = recipient
            return session

    def deliver_local_bundle(self, session: object, bundle: EvidenceBundle) -> None:
        """Commit a trusted-host bundle directly to its in-process recipient.

        Host must produce the bundle from authorized data and give the recipient
        capability only to its authenticated owner. This method coordinates
        disclosure and revocation only within this authority and process. It is
        not a network publisher, process isolation or identity authentication.
        """
        if not isinstance(bundle, EvidenceBundle) or not 1 <= len(bundle.evidence) <= MAX_BUNDLE_SPANS:
            raise ValueError("invalid local bundle")
        if (sum(span.end - span.start for span in bundle.evidence) > MAX_BUNDLE_CHARS or
                any(span.end - span.start > MAX_QUOTE_CHARS for span in bundle.evidence)):
            raise ValueError("local bundle limit reached")
        payload = json.dumps(asdict(bundle), ensure_ascii=True, separators=(",", ":")).encode("ascii")
        if len(payload) > MAX_LOCAL_PAYLOAD_BYTES:
            raise ValueError("local bundle limit reached")
        with self._lock:
            if (type(session) is not _Session or session not in self._sessions or
                    session not in self._local_sessions or session.tenant != self._snapshot.tenant_id or
                    bundle.snapshot_id != self._snapshot.snapshot_id):
                raise PermissionError("access denied")
            recipient = self._local_sessions[session]
            if len(recipient._messages) >= MAX_LOCAL_DELIVERIES:
                raise ValueError("recipient capacity reached")
            evidence = []
            for span in bundle.evidence:
                record = self._records.get(span.document_revision_id)
                if record is None:
                    raise PermissionError("access denied")
                revision = record.revision
                scope = self._sources.get((session.tenant, revision.document_id))
                if (scope is None or (session.tenant, session.subject, scope) not in self._grants or
                        (session.tenant, session.subject, revision.access_scope_id) not in self._grants):
                    raise PermissionError("access denied")
                evidence.append(InternalEvidence(span, verify_evidence_span(revision, record.text, span)))
            # This immutable tuple is owned by the recipient capability; assignment
            # is the disclosure commit under the same lock as policy changes.
            recipient._messages = (*recipient._messages, LocalDelivery(bundle, tuple(evidence)))

    def validate_internal_session(self, session: object, *, snapshot_id: str) -> None:
        """Revalidate a host-only session; this does not authorize delivery."""
        with self._lock:
            if (type(session) is not _Session or session not in self._sessions or
                    session.tenant != self._snapshot.tenant_id or snapshot_id != self._snapshot.snapshot_id):
                raise PermissionError("access denied")

    def evidence_revisions_internal(self, session: object, spans: tuple[EvidenceSpan, ...], *,
                                    snapshot_id: str) -> tuple[DocumentRevision, ...]:
        """Resolve authorized span metadata for the trusted host only."""
        if not isinstance(spans, tuple) or len(spans) > 2000 or any(not isinstance(s, EvidenceSpan) for s in spans):
            raise ValueError("invalid spans")
        with self._lock:
            if (type(session) is not _Session or session not in self._sessions or
                    session.tenant != self._snapshot.tenant_id or snapshot_id != self._snapshot.snapshot_id):
                raise PermissionError("access denied")
            revisions = {}
            for span in spans:
                record = self._records.get(span.document_revision_id)
                if record is None:
                    raise PermissionError("access denied")
                revision = record.revision
                scope = self._sources.get((session.tenant, revision.document_id))
                if (scope is None or (session.tenant, session.subject, scope) not in self._grants or
                        (session.tenant, session.subject, revision.access_scope_id) not in self._grants):
                    raise PermissionError("access denied")
                if revision.revision_id not in revisions:
                    revision.verify_text(record.text)
                if (span.end > len(record.text) or
                        sha256(record.text[span.start:span.end].encode("utf-8")).hexdigest() != span.quote_sha256):
                    raise ValueError("invalid evidence")
                revisions[revision.revision_id] = revision
            return tuple(revisions[key] for key in sorted(revisions))

    def read_evidence_internal(self, session: object, spans: tuple[EvidenceSpan, ...], *,
                               snapshot_id: str, as_of: datetime | None = None) -> tuple[InternalEvidence, ...]:
        """Read a bounded batch after checking current, historical and temporal access."""
        if (not isinstance(spans, tuple) or len(spans) > 20 or
                any(not isinstance(span, EvidenceSpan) for span in spans) or
                sum(span.end - span.start for span in spans) > MAX_BUNDLE_CHARS):
            raise ValueError("invalid evidence batch")
        _utc("as_of", as_of)
        with self._lock:
            if (type(session) is not _Session or session not in self._sessions or
                    session.tenant != self._snapshot.tenant_id or snapshot_id != self._snapshot.snapshot_id):
                raise PermissionError("access denied")
            output = []
            for span in spans:
                record = self._records.get(span.document_revision_id)
                if record is None:
                    raise PermissionError("access denied")
                revision = record.revision
                scope = self._sources.get((session.tenant, revision.document_id))
                if (scope is None or (session.tenant, session.subject, scope) not in self._grants or
                        (session.tenant, session.subject, revision.access_scope_id) not in self._grants or
                        (as_of is not None and effective_status(revision, as_of) is EffectiveStatus.OUTSIDE_INTERVAL)):
                    raise PermissionError("access denied")
                output.append(InternalEvidence(span, verify_evidence_span(revision, record.text, span)))
            return tuple(output)

    def commit_evidence(self, session: object, span: EvidenceSpan, *, snapshot_id: str) -> int:
        """Commit one quote internally, without authorizing external delivery."""
        return self.commit_evidence_batch(session, (span,), snapshot_id=snapshot_id)[0]

    def commit_evidence_batch(self, session: object, spans: tuple[EvidenceSpan, ...], *,
                              snapshot_id: str) -> tuple[int, ...]:
        """Commit a complete bounded batch to the host-only outbox, or none.

        Every current and historical scope and every span is checked while the
        same lock serializes policy changes. The outbox is not publication:
        later delivery must be coordinated with current policy and revocation.
        """
        with self._lock:
            if type(session) is not _Session or session not in self._sessions:
                raise PermissionError("access denied")
            if (not isinstance(spans, tuple) or not 1 <= len(spans) <= MAX_BUNDLE_SPANS or
                    any(not isinstance(span, EvidenceSpan) for span in spans) or
                    snapshot_id != self._snapshot.snapshot_id or session.tenant != self._snapshot.tenant_id):
                raise PermissionError("access denied")
            if len({span.evidence_id for span in spans}) != len(spans):
                raise ValueError("duplicate evidence")
            if (len(self._outbox) + len(spans) > MAX_OUTBOX or
                    sum(span.end - span.start for span in spans) > MAX_BUNDLE_CHARS or
                    any(span.end - span.start > MAX_QUOTE_CHARS for span in spans)):
                raise ValueError("commit limit reached")
            quotes = []
            for span in spans:
                record = self._records.get(span.document_revision_id)
                if record is None:
                    raise PermissionError("access denied")
                revision = record.revision
                scope = self._sources.get((session.tenant, revision.document_id))
                if (scope is None or (session.tenant, session.subject, scope) not in self._grants or
                        (session.tenant, session.subject, revision.access_scope_id) not in self._grants):
                    raise PermissionError("access denied")
                try:
                    quotes.append(verify_evidence_span(revision, record.text, span))
                except ValueError as exc:
                    raise ValueError("invalid evidence") from exc
            first = len(self._outbox) + 1
            entries = tuple(EvidenceEnvelope(first + index, session.tenant, session.recipient,
                                             snapshot_id, span, quote)
                            for index, (span, quote) in enumerate(zip(spans, quotes)))
            self._outbox.extend(entries)
            return tuple(entry.sequence for entry in entries)

    def search_internal(self, session: object, query: str, *, snapshot_id: str,
                        limit: int = 5, budget: CumulativeBudget | None = None,
                        as_of: datetime | None = None) -> tuple[InternalSearchHit, ...]:
        """Rank authorized chunks by distinct lexical overlap, for a trusted host.

        Authorization precedes parsing and ranking. Policy changes invalidate the
        whole result; a later disclosure still requires coordinated publication.
        A search exceeding the total chunk limit fails rather than returning an
        incomplete ranking. Snapshot byte and document limits also apply.
        An optional shared budget charges one iteration per search and one
        candidate per authorized chunk before scoring. Deadline checks are
        cooperative and cannot interrupt an individual parser invocation.
        """
        if not isinstance(query, str) or not query.strip() or len(query) > 1000:
            raise ValueError("invalid query")
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("invalid result limit")
        if budget is not None and not isinstance(budget, CumulativeBudget):
            raise ValueError("invalid budget")
        _utc("as_of", as_of)
        with self._lock:
            if (type(session) is not _Session or session not in self._sessions or
                    session.tenant != self._snapshot.tenant_id or snapshot_id != self._snapshot.snapshot_id):
                raise PermissionError("access denied")
            epoch = self._epoch
            records = []
            for record in self._snapshot.records:
                revision = record.revision
                scope = self._sources.get((session.tenant, revision.document_id))
                if (scope is not None and
                        (session.tenant, session.subject, scope) in self._grants and
                        (session.tenant, session.subject, revision.access_scope_id) in self._grants and
                        (as_of is None or effective_status(revision, as_of) is not EffectiveStatus.OUTSIDE_INTERVAL)):
                    records.append(record)
        if budget is not None:
            budget.consume("iterations", 1)
        terms = set(_TOKEN.findall(query.casefold()))
        matches: list[InternalSearchHit] = []
        remaining = MAX_SEARCH_CHUNKS
        for record in sorted(records, key=lambda item: item.revision.revision_id):
            if budget is not None:
                budget.check_deadline()
            if remaining == 0 and record.text:
                raise ValueError("search chunk limit reached")
            try:
                parsed = parse_utf8(record.text.encode("utf-8"), revision_id=record.revision.revision_id,
                                    max_chunk_chars=500, max_chunks=max(remaining, 1))
            except ValueError as exc:
                raise ValueError("search chunk limit reached") from exc
            remaining -= len(parsed.chunks)
            for chunk in parsed.chunks:
                if budget is not None:
                    budget.consume("candidates", 1)
                score = len(terms & set(_TOKEN.findall(chunk.text.casefold())))
                if score:
                    quote = verify_evidence_span(record.revision, record.text, chunk.evidence)
                    matches.append(InternalSearchHit(chunk.evidence, quote, score))
        matches.sort(key=lambda hit: (-hit.score, hit.span.document_revision_id, hit.span.start))
        if budget is not None:
            budget.check_deadline()
        with self._lock:
            if session not in self._sessions or self._epoch != epoch:
                raise PermissionError("access denied")
        if budget is not None:
            budget.check_deadline()
        return tuple(matches[:limit])

    def expand_atlas_internal(self, session: object, seeds: tuple[str, ...], *,
                              snapshot_id: str, max_hops: int = 2,
                              max_edges: int = 100, max_sentences: int = 1000,
                              max_relations: int = 100,
                              alias_reviews: tuple[AliasReview, ...] = (),
                              budget: CumulativeBudget | None = None,
                              as_of: datetime | None = None) -> InternalExpansion:
        """Build and navigate a filtered candidate graph for the trusted host.

        Historical and current scope grants are checked before extraction and
        traversal. Reviewed alias evidence must belong to that same filtered
        snapshot. Any policy change during computation discards the result.
        The derived graph has its own filtered snapshot ID. This is not a
        publication API, nor does it coordinate later delivery with revocation.
        The optional budget checks deadlines around construction, but cannot
        interrupt extraction or parsing already in progress.
        """
        _utc("as_of", as_of)
        with self._lock:
            if (type(session) is not _Session or session not in self._sessions or
                    session.tenant != self._snapshot.tenant_id or snapshot_id != self._snapshot.snapshot_id):
                raise PermissionError("access denied")
            epoch = self._epoch
            records = []
            for record in self._snapshot.records:
                revision = record.revision
                scope = self._sources.get((session.tenant, revision.document_id))
                if (scope is not None and
                        (session.tenant, session.subject, scope) in self._grants and
                        (session.tenant, session.subject, revision.access_scope_id) in self._grants and
                        (as_of is None or effective_status(revision, as_of) is not EffectiveStatus.OUTSIDE_INTERVAL)):
                    records.append(record)
        if budget is not None and not isinstance(budget, CumulativeBudget):
            raise ValueError("invalid budget")
        if budget is not None:
            budget.check_deadline()
        filtered = ImmutableSnapshot(session.tenant, tuple(records))
        graph = build_candidate_graph(filtered, max_sentences=max_sentences, max_relations=max_relations)
        if budget is not None:
            budget.check_deadline()
        try:
            aliases = ReviewedAliases(filtered, alias_reviews) if alias_reviews != () else None
        except ValueError as exc:
            raise PermissionError("access denied") from exc
        result = expand_internal(graph, seeds, max_hops=max_hops, max_edges=max_edges, aliases=aliases, budget=budget)
        with self._lock:
            if session not in self._sessions or self._epoch != epoch:
                raise PermissionError("access denied")
        if budget is not None:
            budget.check_deadline()
        return result

    def find_literal_conflicts_internal(self, session: object, seeds: tuple[EvidenceSpan, ...], *,
                                        snapshot_id: str, budget: CumulativeBudget,
                                        as_of: datetime | None = None) -> ConflictExtraction:
        """Scan a bounded, prefiltered corpus for candidate conflicts touching seeds.

        This host-only operation does not resolve source authority or authorize
        disclosure. The detector handles at most 20 authorized revisions; its
        extraction and individual parsing calls are not interruptible.
        """
        if not isinstance(budget, CumulativeBudget) or not isinstance(seeds, tuple) or not 1 <= len(seeds) <= 1220:
            raise ValueError("invalid conflict scan inputs")
        if any(not isinstance(span, EvidenceSpan) for span in seeds):
            raise ValueError("invalid conflict scan inputs")
        _utc("as_of", as_of)
        with self._lock:
            if (type(session) is not _Session or session not in self._sessions or
                    session.tenant != self._snapshot.tenant_id or snapshot_id != self._snapshot.snapshot_id):
                raise PermissionError("access denied")
            epoch = self._epoch
            records = []
            for record in self._snapshot.records:
                revision = record.revision
                scope = self._sources.get((session.tenant, revision.document_id))
                if (scope is not None and (session.tenant, session.subject, scope) in self._grants and
                        (session.tenant, session.subject, revision.access_scope_id) in self._grants and
                        (as_of is None or effective_status(revision, as_of) is not EffectiveStatus.OUTSIDE_INTERVAL)):
                    records.append(record)
            permitted = {record.revision.revision_id: record for record in records}
            for span in seeds:
                record = permitted.get(span.document_revision_id)
                if record is None:
                    raise PermissionError("access denied")
                try:
                    verify_evidence_span(record.revision, record.text, span)
                except ValueError as exc:
                    raise ValueError("invalid evidence") from exc
        budget.consume("iterations", 1)
        records.sort(key=lambda item: item.revision.revision_id)
        truncated = len(records) > 20
        parsed = []
        for record in records[:20]:
            budget.consume("candidates", 1)
            parsed.append(parse_utf8(record.text.encode("utf-8"), revision_id=record.revision.revision_id))
        budget.check_deadline()
        extraction = detect_literal_conflicts(tuple(parsed))
        budget.check_deadline()
        conflicts = tuple(item for item in extraction.conflicts if any(
            span.document_revision_id == seed.document_revision_id and
            span.start < seed.end and seed.start < span.end
            for span in (item.positive, item.negative) for seed in seeds))
        with self._lock:
            if session not in self._sessions or self._epoch != epoch:
                raise PermissionError("access denied")
        return ConflictExtraction(conflicts, extraction.sentences_examined, truncated or extraction.truncated)

    def extract_conditionals_internal(self, session: object, seeds: tuple[EvidenceSpan, ...], *,
                                      snapshot_id: str, budget: CumulativeBudget,
                                      as_of: datetime | None = None) -> ConditionalExtraction:
        """Extract candidates overlapping authorized seeds, for the host only."""
        if not isinstance(budget, CumulativeBudget) or not isinstance(seeds, tuple) or not 1 <= len(seeds) <= 1220:
            raise ValueError("invalid conditional extraction inputs")
        _utc("as_of", as_of)
        revisions = self.evidence_revisions_internal(session, seeds, snapshot_id=snapshot_id)
        if any(as_of is not None and effective_status(r, as_of) is EffectiveStatus.OUTSIDE_INTERVAL for r in revisions):
            raise PermissionError("access denied")
        with self._lock:
            if type(session) is not _Session or session not in self._sessions:
                raise PermissionError("access denied")
            epoch = self._epoch
            records = tuple(self._records[revision.revision_id] for revision in revisions)
        budget.consume("iterations", 1)
        truncated = len(records) > 20
        examined = 0
        candidates = []
        for record in records[:20]:
            if examined >= 1000 or len(candidates) >= 100:
                truncated = True
                break
            budget.consume("candidates", 1)
            parsed = parse_utf8(record.text.encode("utf-8"), revision_id=record.revision.revision_id)
            extraction = extract_conditional_requirements(parsed, max_sentences=1000 - examined,
                                                         max_candidates=100 - len(candidates))
            budget.check_deadline()
            examined += extraction.sentences_examined
            truncated = truncated or extraction.truncated
            for candidate in extraction.candidates:
                span = candidate.evidence
                if any(span.document_revision_id == seed.document_revision_id and
                       span.start < seed.end and seed.start < span.end for seed in seeds):
                    candidates.append(candidate)
        with self._lock:
            if session not in self._sessions or self._epoch != epoch:
                raise PermissionError("access denied")
        budget.check_deadline()
        return ConditionalExtraction(tuple(candidates), examined, truncated)

    def inspect_internal_outbox(self) -> tuple[EvidenceEnvelope, ...]:
        """Trusted-host inspection only; NOT a safe recipient delivery API."""
        with self._lock:
            return tuple(self._outbox)
