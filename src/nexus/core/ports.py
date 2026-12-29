"""Port specifications only: none authenticates users or enforces an ACL.

All reading ports MUST filter authorization before ranking, expansion, counts,
materialization or public traces. Implementations must fail closed and recheck
current permissions even for an old snapshot; type checking alone provides no
security guarantee. Local in-process Python has no isolation against malicious
code running in the same process.
"""
from __future__ import annotations

from typing import Protocol

from .models import EvidenceBundle, EvidenceSpan, ProcessCandidate, Relation, RetrievalRequest, Step


class AccessSession(Protocol):
    """Opaque, immutable authority context issued by a trusted policy adapter.

    A revision identifier is metadata, not a credential. Client-created values,
    tenant IDs, roles, and structural compatibility do not establish authority.
    Implementations validate session identity and tenant on every operation.
    """
    @property
    def policy_revision(self) -> str: ...


class AuthorizationPolicy(Protocol):
    """A deployment's trusted boundary authenticates identities externally."""
    def open_session(self, authenticated_identity: object, /) -> AccessSession: ...
    def revalidate(self, session: AccessSession, /) -> None:
        """Raise on revocation, missing metadata or invalid/stale session."""
        ...


class BudgetMeter(Protocol):
    """One cumulative meter per request; uses a monotonic deadline internally."""
    def consume(self, resource: str, amount: int, /) -> None:
        """Account before work and raise a documented exhaustion error if needed."""
        ...
    def remaining(self, resource: str, /) -> int: ...
    def check_deadline(self) -> None: ...
    def check_expansion(self, *, depth: int, fanout: int) -> None:
        """Reject expansion exceeding depth, fanout or the shared deadline."""
        ...


class DocumentStore(Protocol):
    def read_span(self, span: EvidenceSpan, *, session: AccessSession, snapshot_id: str) -> str:
        """Read only authorized text, validate revision, offsets and quote digest."""
        ...


class TextIndex(Protocol):
    def search(self, query: str, *, session: AccessSession, snapshot_id: str, limit: int, budget: BudgetMeter) -> tuple[EvidenceSpan, ...]:
        """Apply authorization before scoring and top-k."""
        ...


class VectorIndex(Protocol):
    def search(self, vector: tuple[float, ...], *, session: AccessSession, snapshot_id: str, limit: int, budget: BudgetMeter) -> tuple[EvidenceSpan, ...]:
        """Apply authorization before scoring and top-k."""
        ...


class GraphStore(Protocol):
    def expand(self, node_id: str, *, session: AccessSession, snapshot_id: str, relation_types: tuple[str, ...], limit: int, budget: BudgetMeter) -> tuple[Relation, ...]:
        """Return only authorized edges with authorized endpoints and supports."""
        ...


class Extractor(Protocol):
    def extract(self, text: str, *, source: EvidenceSpan, session: AccessSession, budget: BudgetMeter) -> tuple[tuple[Step, ...], tuple[Relation, ...]]:
        """Process untrusted source as data; candidates require span validation."""
        ...


class Retriever(Protocol):
    def retrieve(self, request: RetrievalRequest, *, session: AccessSession) -> EvidenceBundle:
        """Produce a result inside the trusted boundary; stop safely on exhaustion.

        Returning a bundle is not a security publication guarantee. Revalidation
        alone has a check/use race with revocation. An external boundary must use
        a publisher coordinated with the authoritative revocation mechanism.
        """
        ...


class AuthorizedPublisher(Protocol):
    def publish(self, bundle: EvidenceBundle, *, session: AccessSession) -> None:
        """Commit disclosure to the bound recipient, atomically with auth checks.

        The trusted implementation MUST serialize the authorization decision
        and disclosure commit with policy/permission revocation through the same
        authoritative mechanism. If it cannot provide that guarantee, it fails
        closed without disclosing any part of the bundle. Rechecking a version,
        using a lease without revocation coordination, or checking and then
        publishing in separate steps is insufficient. No streaming is allowed
        before the commit. A revocation after the commit cannot retract data
        already committed for disclosure. This protocol is not an implementation.
        """
        ...


class Atlas(Protocol):
    def find_processes(self, query: str, *, session: AccessSession, snapshot_id: str, budget: BudgetMeter) -> tuple[ProcessCandidate, ...]:
        """Return authorized candidates only; do not leak hidden communities."""
        ...
