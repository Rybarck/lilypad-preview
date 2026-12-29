"""An in-memory policy for trusted hosts, not an authentication boundary.

All administration and issuance calls must originate from trusted host code.
Do not expose this object or its mutation methods to users, models or documents.
Checks alone do not coordinate authorization with disclosure or revocation.
"""
from __future__ import annotations

from dataclasses import dataclass
from threading import RLock

MAX_GRANTS = 10_000
MAX_SESSIONS = 1000


def _identifier(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 512


@dataclass(frozen=True, eq=False, slots=True, repr=False)
class _Session:
    _tenant: str
    _subject: str
    _revision: str

    @property
    def policy_revision(self) -> str:
        return self._revision


class MemoryAuthorizationPolicy:
    """Explicit per-subject grants, conservatively invalidated on any change.

    A host authenticates a subject externally and calls issue_session itself.
    Scope IDs must identify a single tenant's resources unambiguously. Existing
    sessions become invalid after any grant/revoke, even for unrelated subjects.
    Grants and outstanding sessions are bounded; effective changes invalidate
    sessions and release their capacity. This is a local building block, not an
    ACL-enabled retrieval implementation.
    """

    def __init__(self) -> None:
        self._lock = RLock()
        self._revision = 0
        self._grants: set[tuple[str, str, str]] = set()
        self._sessions: set[_Session] = set()

    def _change(self) -> None:
        self._revision += 1
        self._sessions.clear()

    def grant(self, tenant_id: str, subject_id: str, scope_id: str) -> None:
        if not all(map(_identifier, (tenant_id, subject_id, scope_id))):
            raise ValueError("tenant, subject and scope are required")
        with self._lock:
            key = (tenant_id, subject_id, scope_id)
            if key not in self._grants:
                if len(self._grants) >= MAX_GRANTS:
                    raise ValueError("grant limit reached")
                self._grants.add(key)
                self._change()

    def revoke(self, tenant_id: str, subject_id: str, scope_id: str) -> None:
        if not all(map(_identifier, (tenant_id, subject_id, scope_id))):
            raise ValueError("tenant, subject and scope are required")
        with self._lock:
            key = (tenant_id, subject_id, scope_id)
            if key in self._grants:
                self._grants.remove(key)
                self._change()

    def issue_session(self, tenant_id: str, subject_id: str) -> _Session:
        """Host-only: issue after external authentication, never from input alone."""
        if not all(map(_identifier, (tenant_id, subject_id))):
            raise ValueError("tenant and subject are required")
        with self._lock:
            if len(self._sessions) >= MAX_SESSIONS:
                raise ValueError("session limit reached")
            session = _Session(tenant_id, subject_id, str(self._revision))
            self._sessions.add(session)
            return session

    def revalidate(self, session: object, /) -> None:
        with self._lock:
            if type(session) is not _Session or session not in self._sessions:
                raise PermissionError("access denied")

    def check(self, session: object, tenant_id: object, scope_id: object) -> None:
        """Fail closed for stale/foreign sessions, tenant mismatch or missing ACL."""
        with self._lock:
            self.revalidate(session)
            if (not _identifier(tenant_id) or not _identifier(scope_id) or
                    session._tenant != tenant_id or
                    (session._tenant, session._subject, scope_id) not in self._grants):
                raise PermissionError("access denied")
