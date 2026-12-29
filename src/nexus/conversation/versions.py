"""Persist conservative workspace generations for host-managed invalidation.

This is an internal building block, not authentication, access control, or a
publication boundary. The host must coordinate every source, permission, and
derived-state mutation with a generation advance in the same trusted atomic
boundary. Separate SQLite transactions cannot provide that guarantee.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import secrets
import sqlite3
from threading import RLock
from typing import Iterator, TypedDict

MAX_SCOPE_CHARS = 256
MAX_WORKSPACES = 10_000
MAX_GENERATION = 9_223_372_036_854_775_807


class WorkspaceStamp(TypedDict):
    """An observation, not an authorization credential or publication lease."""

    namespace: str
    generation: int


def _scope(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_SCOPE_CHARS:
        raise ValueError("invalid workspace scope")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError:
        raise ValueError("invalid workspace scope") from None
    return value


class WorkspaceVersions:
    """Conservatively invalidate workspace-derived history and evidence.

    The caller owns the SQLite path and host security. All methods require a
    host-bound owner/workspace scope; neither string authenticates its caller.
    ``register`` is explicit, and unknown scopes fail closed. ``advance`` is
    intentionally not content-based, so a revert cannot revive old stamps.
    A new database receives a new random namespace, preventing restart ABA.
    """

    def __init__(self, path: str | Path) -> None:
        if not isinstance(path, (str, Path)) or not str(path).strip():
            raise ValueError("invalid database path")
        self._lock = RLock()
        self._db = sqlite3.connect(str(path), timeout=5, isolation_level=None, check_same_thread=False)
        with self._transaction():
            self._db.execute("""CREATE TABLE IF NOT EXISTS nexus_workspace_versions (
                owner_id TEXT NOT NULL, workspace_id TEXT NOT NULL,
                namespace TEXT NOT NULL, generation INTEGER NOT NULL,
                PRIMARY KEY (owner_id, workspace_id))""")

    @contextmanager
    def _transaction(self) -> Iterator[None]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            else:
                self._db.execute("COMMIT")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def register(self, owner_id: str, workspace_id: str) -> WorkspaceStamp:
        """Create a namespace once, returning its current generation."""
        owner, workspace = _scope(owner_id), _scope(workspace_id)
        with self._transaction():
            row = self._db.execute("SELECT namespace, generation FROM nexus_workspace_versions "
                                   "WHERE owner_id=? AND workspace_id=?", (owner, workspace)).fetchone()
            if row is None:
                if self._db.execute("SELECT count(*) FROM nexus_workspace_versions").fetchone()[0] >= MAX_WORKSPACES:
                    raise ValueError("workspace limit reached")
                row = (secrets.token_urlsafe(32), 0)
                self._db.execute("INSERT INTO nexus_workspace_versions VALUES (?, ?, ?, ?)",
                                 (owner, workspace, *row))
            return {"namespace": row[0], "generation": row[1]}

    def current(self, owner_id: str, workspace_id: str) -> WorkspaceStamp:
        """Read current version for a known scope; unknown scopes fail closed."""
        owner, workspace = _scope(owner_id), _scope(workspace_id)
        with self._lock:
            row = self._db.execute("SELECT namespace, generation FROM nexus_workspace_versions "
                                   "WHERE owner_id=? AND workspace_id=?", (owner, workspace)).fetchone()
            if row is None:
                raise PermissionError("workspace unavailable")
            return {"namespace": row[0], "generation": row[1]}

    def advance(self, owner_id: str, workspace_id: str) -> WorkspaceStamp:
        """Invalidate all earlier observations for this known workspace.

        Integration must coordinate the advance with the underlying mutation;
        calling this method separately cannot eliminate race conditions.
        """
        owner, workspace = _scope(owner_id), _scope(workspace_id)
        with self._transaction():
            row = self._db.execute("SELECT namespace, generation FROM nexus_workspace_versions "
                                   "WHERE owner_id=? AND workspace_id=?", (owner, workspace)).fetchone()
            if row is None:
                raise PermissionError("workspace unavailable")
            if row[1] >= MAX_GENERATION:
                raise ValueError("workspace generation limit reached")
            generation = row[1] + 1
            self._db.execute("UPDATE nexus_workspace_versions SET generation=? WHERE owner_id=? AND workspace_id=?",
                             (generation, owner, workspace))
            return {"namespace": row[0], "generation": generation}

    def is_current(self, owner_id: str, workspace_id: str, stamp: object) -> bool:
        """Compare a stored observation, returning false for invalid/missing data.

        Equality indicates only that this registry has not been advanced; it
        does not prove permission, source integrity, or safe publication.
        """
        owner, workspace = _scope(owner_id), _scope(workspace_id)
        if (not isinstance(stamp, dict) or set(stamp) != {"namespace", "generation"} or
                not isinstance(stamp["namespace"], str) or not 1 <= len(stamp["namespace"]) <= 128 or
                type(stamp["generation"]) is not int or not 0 <= stamp["generation"] <= MAX_GENERATION):
            return False
        with self._lock:
            row = self._db.execute("SELECT namespace, generation FROM nexus_workspace_versions "
                                   "WHERE owner_id=? AND workspace_id=?", (owner, workspace)).fetchone()
            return row is not None and row == (stamp["namespace"], stamp["generation"])
