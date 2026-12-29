"""Current source classifications for an explicitly trusted in-process host.

This registry is not authentication, a read authorization check or a publisher.
The host controls every method and must not expose administrative operations to
users, models or documents. Its lock serializes registry operations only; it
does not coordinate grants or disclosure with classification changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from threading import RLock

MAX_SOURCES = 1000


def _valid(value: object, limit: int) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit


@dataclass(frozen=True, slots=True)
class SourceState:
    """A current classification and the registry epoch observed with it.

    The epoch is global to this registry, so unrelated changes conservatively
    invalidate a caller's observation. It is not a credential or a lease.
    """

    scope_id: str
    registry_revision: int


class MemorySourceRegistry:
    """Current per-tenant source classification; unknown/removed fail closed.

    This object is host-only and ephemeral. Mutations are synchronized with
    lookups within this instance. The number of sources is bounded; external
    authorization and publication must be coordinated separately by an
    appropriate trusted boundary.
    """

    def __init__(self) -> None:
        self._lock = RLock()
        self._revision = 0
        self._scopes: dict[tuple[str, str], str] = {}

    def set_scope(self, tenant_id: str, document_id: str, scope_id: str) -> None:
        """Register, reclassify or explicitly reinstate a source."""
        if not (_valid(tenant_id, 512) and _valid(document_id, 4096) and _valid(scope_id, 512)):
            raise ValueError("tenant, document and scope are required")
        with self._lock:
            key = (tenant_id, document_id)
            if self._scopes.get(key) != scope_id:
                if key not in self._scopes and len(self._scopes) >= MAX_SOURCES:
                    raise ValueError("source limit reached")
                self._scopes[key] = scope_id
                self._revision += 1

    def remove(self, tenant_id: str, document_id: str) -> None:
        """Make a source unavailable; removing an already absent source is a no-op."""
        if not (_valid(tenant_id, 512) and _valid(document_id, 4096)):
            raise ValueError("tenant and document are required")
        with self._lock:
            key = (tenant_id, document_id)
            if key in self._scopes:
                del self._scopes[key]
                self._revision += 1

    def current(self, tenant_id: object, document_id: object) -> SourceState:
        """Return a host-only observation or deny without revealing existence."""
        if not (_valid(tenant_id, 512) and _valid(document_id, 4096)):
            raise PermissionError("access denied")
        with self._lock:
            scope = self._scopes.get((tenant_id, document_id))
            if scope is None:
                raise PermissionError("access denied")
            return SourceState(scope, self._revision)
