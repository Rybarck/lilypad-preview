"""Internal snapshot span reads for a trusted, single-process host.

This component is not a publication boundary. Authorization can change after
the final check and before a caller discloses a result. Hosts must coordinate
disclosure atomically with revocation before serving protected data.
The reader checks both the snapshot scope and a host-maintained current source
registry. These separate checks are not atomic with publication or each other.
"""
from __future__ import annotations

from nexus.core.documents import verify_evidence_span
from nexus.core.models import EvidenceSpan
from nexus.security.memory import MemoryAuthorizationPolicy
from nexus.security.sources import MemorySourceRegistry
from nexus.storage.snapshot import ImmutableSnapshot


class AuthorizedSnapshotReader:
    """Read one source span after checking its tenant and current scope.

    The trusted host alone holds the reader, snapshot, and policy. Revision IDs
    are interpreted only inside this snapshot, never as global identifiers.
    A missing revision, wrong snapshot, and inaccessible revision all produce
    the same generic access error. Integrity errors are also deliberately terse.
    Historical and current scopes are both required, conservatively.
    No returned value is safe for external publication without an atomic host
    publisher coordinated with the authoritative revocation mechanism.
    """

    def __init__(self, snapshot: ImmutableSnapshot, policy: MemoryAuthorizationPolicy,
                 sources: MemorySourceRegistry) -> None:
        if not isinstance(snapshot, ImmutableSnapshot) or not isinstance(policy, MemoryAuthorizationPolicy) or not isinstance(sources, MemorySourceRegistry):
            raise ValueError("expected trusted snapshot, policy and source registry")
        self._snapshot = snapshot
        self._policy = policy
        self._sources = sources
        self._records = {record.revision.revision_id: record for record in snapshot.records}

    def read_span(self, span: EvidenceSpan, *, session: object, snapshot_id: str) -> str:
        """Check authorization before materializing and verifying the quote."""
        self._policy.revalidate(session)
        if not isinstance(span, EvidenceSpan):
            raise ValueError("invalid evidence")
        if snapshot_id != self._snapshot.snapshot_id:
            raise PermissionError("access denied")
        record = self._records.get(span.document_revision_id)
        if record is None:
            raise PermissionError("access denied")
        revision = record.revision
        state = self._sources.current(self._snapshot.tenant_id, revision.document_id)
        self._policy.check(session, self._snapshot.tenant_id, revision.access_scope_id)
        self._policy.check(session, self._snapshot.tenant_id, state.scope_id)
        try:
            quote = verify_evidence_span(revision, record.text, span)
        except ValueError as exc:
            raise ValueError("invalid evidence") from exc
        # Revalidation catches revocation during verification, not the race
        # between return and publication. Only a coordinated publisher can do so.
        self._policy.check(session, self._snapshot.tenant_id, revision.access_scope_id)
        self._policy.check(session, self._snapshot.tenant_id, state.scope_id)
        if self._sources.current(self._snapshot.tenant_id, revision.document_id) != state:
            raise PermissionError("access denied")
        return quote
