"""Bounded local SQLite conversation storage for a trusted host.

Owner and workspace are namespaces supplied by a trusted caller, not
credentials. This store does not authenticate, encrypt, manage file permissions,
or reauthorize evidence. Do not use it as a protected multi-user boundary.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import sqlite3
from threading import RLock
from typing import Any, Iterator

MAX_SCOPE = 256
MAX_TITLE = 200
MAX_CONTENT = 20_000
MAX_METADATA_BYTES = 20_000
MAX_CONVERSATIONS = 1_000
MAX_MESSAGES = 1_000
DEFAULT_TITLE = "Nova conversa"


def _text(value: object, name: str, maximum: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"invalid {name}")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError:
        raise ValueError(f"invalid {name}") from None
    return value


def _scope(owner_id: object, workspace_id: object) -> tuple[str, str]:
    return _text(owner_id, "owner", MAX_SCOPE), _text(workspace_id, "workspace", MAX_SCOPE)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode_metadata(metadata: dict[str, Any] | None) -> str:
    if metadata is not None and not isinstance(metadata, dict):
        raise ValueError("invalid metadata")
    try:
        raw = json.dumps(metadata if metadata is not None else {}, ensure_ascii=False,
                         allow_nan=False, separators=(",", ":"))
        if len(raw.encode("utf-8", errors="strict")) > MAX_METADATA_BYTES:
            raise ValueError("metadata limit reached")
    except (TypeError, UnicodeError, RecursionError):
        raise ValueError("invalid metadata") from None
    return raw


class ConversationStore:
    """Persist conversations using explicit owner/workspace scopes.

    Caller supplies a path to a location appropriate for unencrypted local
    data. SQLite stores message and metadata content in plaintext and may use
    journaling files. No directories are created or policies inferred.
    """

    def __init__(self, path: str | Path) -> None:
        if not isinstance(path, (str, Path)) or not str(path).strip():
            raise ValueError("invalid database path")
        self._lock = RLock()
        self._db = sqlite3.connect(str(path), timeout=5, isolation_level=None, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        with self._transaction():
            self._db.execute("""CREATE TABLE IF NOT EXISTS nexus_conversations (
                id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, workspace_id TEXT NOT NULL,
                title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            self._db.execute("""CREATE INDEX IF NOT EXISTS nexus_conversations_scope
                ON nexus_conversations(owner_id, workspace_id, updated_at)""")
            self._db.execute("""CREATE TABLE IF NOT EXISTS nexus_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL REFERENCES nexus_conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL, content TEXT NOT NULL, metadata TEXT NOT NULL, created_at TEXT NOT NULL)""")
            self._db.execute("""CREATE INDEX IF NOT EXISTS nexus_messages_conversation
                ON nexus_messages(conversation_id, id)""")
            self._db.execute("""CREATE TABLE IF NOT EXISTS nexus_checkpoint_threads (
                conversation_id TEXT NOT NULL REFERENCES nexus_conversations(id) ON DELETE CASCADE,
                thread_id TEXT NOT NULL,
                PRIMARY KEY (conversation_id, thread_id))""")
            self._db.execute("""CREATE TABLE IF NOT EXISTS nexus_conversation_summaries (
                conversation_id TEXT PRIMARY KEY REFERENCES nexus_conversations(id) ON DELETE CASCADE,
                through_message_id INTEGER NOT NULL, content TEXT NOT NULL, stamp TEXT NOT NULL)""")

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

    def _require(self, owner: str, workspace: str, conversation_id: object) -> sqlite3.Row:
        if not isinstance(conversation_id, str) or len(conversation_id) > 128:
            raise PermissionError("conversation unavailable")
        row = self._db.execute("SELECT id, title, created_at, updated_at FROM nexus_conversations "
                               "WHERE id = ? AND owner_id = ? AND workspace_id = ?",
                               (conversation_id, owner, workspace)).fetchone()
        if row is None:
            raise PermissionError("conversation unavailable")
        return row

    def create(self, owner_id: str, workspace_id: str) -> str:
        owner, workspace = _scope(owner_id, workspace_id)
        conversation_id, now = secrets.token_urlsafe(24), _now()
        with self._transaction():
            count = self._db.execute("SELECT count(*) FROM nexus_conversations WHERE owner_id=? AND workspace_id=?",
                                     (owner, workspace)).fetchone()[0]
            if count >= MAX_CONVERSATIONS:
                raise ValueError("conversation limit reached")
            self._db.execute("INSERT INTO nexus_conversations VALUES (?, ?, ?, ?, ?, ?)",
                             (conversation_id, owner, workspace, DEFAULT_TITLE, now, now))
        return conversation_id

    def list(self, owner_id: str, workspace_id: str, *, query: str = "") -> list[dict[str, Any]]:
        owner, workspace = _scope(owner_id, workspace_id)
        if not isinstance(query, str) or len(query) > MAX_TITLE:
            raise ValueError("invalid query")
        try:
            query.encode("utf-8", errors="strict")
        except UnicodeError:
            raise ValueError("invalid query") from None
        with self._lock:
            rows = self._db.execute("SELECT id, title, created_at, updated_at FROM nexus_conversations "
                                    "WHERE owner_id=? AND workspace_id=? "
                                    "ORDER BY updated_at DESC, id", (owner, workspace)).fetchall()
            needle = query.casefold()
            return [dict(row) for row in rows if needle in row["title"].casefold()]

    def get(self, owner_id: str, workspace_id: str, conversation_id: str) -> dict[str, Any]:
        owner, workspace = _scope(owner_id, workspace_id)
        with self._lock:
            row = self._require(owner, workspace, conversation_id)
            messages = self._db.execute("SELECT id, role, content, metadata, created_at FROM nexus_messages "
                                        "WHERE conversation_id=? ORDER BY id", (row["id"],)).fetchall()
            return {**dict(row), "messages": [{**dict(message), "metadata": json.loads(message["metadata"])}
                                               for message in messages]}

    def rename(self, owner_id: str, workspace_id: str, conversation_id: str, title: str) -> None:
        owner, workspace = _scope(owner_id, workspace_id)
        title = _text(title, "title", MAX_TITLE).strip()
        with self._transaction():
            self._require(owner, workspace, conversation_id)
            self._db.execute("UPDATE nexus_conversations SET title=?, updated_at=? WHERE id=?",
                             (title, _now(), conversation_id))

    def delete(self, owner_id: str, workspace_id: str, conversation_id: str) -> None:
        owner, workspace = _scope(owner_id, workspace_id)
        with self._transaction():
            self._require(owner, workspace, conversation_id)
            self._db.execute("DELETE FROM nexus_conversations WHERE id=?", (conversation_id,))

    def branch(self, owner_id: str, workspace_id: str, conversation_id: str,
               message_id: int, *, mode: str) -> tuple[str, str]:
        """Branch before a user turn for editing or regenerating without data loss.

        A regeneration anchor is an assistant message immediately preceded by
        its user message. The returned text is supplied again by the host as a
        new turn; the original conversation is never changed.
        """
        owner, workspace = _scope(owner_id, workspace_id)
        if type(message_id) is not int or message_id <= 0 or mode not in ("edit", "regenerate"):
            raise ValueError("invalid branch request")
        branch_id, now = secrets.token_urlsafe(24), _now()
        with self._transaction():
            source = self._require(owner, workspace, conversation_id)
            count = self._db.execute("SELECT count(*) FROM nexus_conversations WHERE owner_id=? AND workspace_id=?",
                                     (owner, workspace)).fetchone()[0]
            if count >= MAX_CONVERSATIONS:
                raise ValueError("conversation limit reached")
            anchor = self._db.execute("SELECT id, role, content, metadata FROM nexus_messages WHERE conversation_id=? AND id=?",
                                      (conversation_id, message_id)).fetchone()
            if anchor is None or anchor["role"] != ("user" if mode == "edit" else "assistant"):
                raise PermissionError("message unavailable")
            if mode == "regenerate":
                if json.loads(anchor["metadata"]).get("temporary_attachments"):
                    raise ValueError("Reenvie os anexos temporários para regenerar esta resposta.")
                anchor = self._db.execute("SELECT id, role, content FROM nexus_messages WHERE conversation_id=? AND id<? "
                                          "ORDER BY id DESC LIMIT 1", (conversation_id, message_id)).fetchone()
                if anchor is None or anchor["role"] != "user":
                    raise PermissionError("message unavailable")
            title = (source["title"][:MAX_TITLE - 14] + " (ramificação)")[:MAX_TITLE]
            self._db.execute("INSERT INTO nexus_conversations VALUES (?, ?, ?, ?, ?, ?)",
                             (branch_id, owner, workspace, title, now, now))
            self._db.execute("INSERT INTO nexus_messages(conversation_id, role, content, metadata, created_at) "
                             "SELECT ?, role, content, metadata, created_at FROM nexus_messages "
                             "WHERE conversation_id=? AND id<? ORDER BY id", (branch_id, conversation_id, anchor["id"]))
            return branch_id, anchor["content"]

    def track_checkpoint(self, owner_id: str, workspace_id: str, conversation_id: str, thread_id: str) -> None:
        """Record a host-generated thread so it can be removed with the chat."""
        owner, workspace = _scope(owner_id, workspace_id)
        thread = _text(thread_id, "checkpoint thread", 256)
        with self._transaction():
            self._require(owner, workspace, conversation_id)
            existing = self._db.execute("SELECT 1 FROM nexus_checkpoint_threads WHERE conversation_id=? AND thread_id=?",
                                        (conversation_id, thread)).fetchone()
            if existing is None:
                count = self._db.execute("SELECT count(*) FROM nexus_checkpoint_threads WHERE conversation_id=?",
                                         (conversation_id,)).fetchone()[0]
                if count >= MAX_MESSAGES:
                    raise ValueError("checkpoint thread limit reached")
            self._db.execute("INSERT OR IGNORE INTO nexus_checkpoint_threads VALUES (?, ?)",
                             (conversation_id, thread))

    def checkpoint_threads(self, owner_id: str, workspace_id: str, conversation_id: str) -> tuple[str, ...]:
        owner, workspace = _scope(owner_id, workspace_id)
        with self._lock:
            self._require(owner, workspace, conversation_id)
            rows = self._db.execute("SELECT thread_id FROM nexus_checkpoint_threads WHERE conversation_id=? ORDER BY thread_id",
                                    (conversation_id,)).fetchall()
            return tuple(row[0] for row in rows)

    def get_summary(self, owner_id: str, workspace_id: str, conversation_id: str) -> dict[str, Any] | None:
        """Read derived conversation memory; caller must validate its stamp."""
        owner, workspace = _scope(owner_id, workspace_id)
        with self._lock:
            self._require(owner, workspace, conversation_id)
            row = self._db.execute("SELECT through_message_id, content, stamp FROM nexus_conversation_summaries "
                                   "WHERE conversation_id=?", (conversation_id,)).fetchone()
            if row is None:
                return None
            return {"through_message_id": row[0], "content": row[1], "stamp": json.loads(row[2])}

    def save_summary(self, owner_id: str, workspace_id: str, conversation_id: str,
                     through_message_id: int, content: str, stamp: dict[str, Any]) -> None:
        """Atomically persist bounded memory derived from committed messages."""
        owner, workspace = _scope(owner_id, workspace_id)
        content = _text(content, "summary", 4000)
        if type(through_message_id) is not int or through_message_id <= 0 or not isinstance(stamp, dict):
            raise ValueError("invalid summary metadata")
        try:
            raw_stamp = json.dumps(stamp, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(",", ":"))
        except (TypeError, ValueError, RecursionError) as exc:
            raise ValueError("invalid summary metadata") from exc
        if len(raw_stamp) > 1000:
            raise ValueError("invalid summary metadata")
        with self._transaction():
            self._require(owner, workspace, conversation_id)
            if self._db.execute("SELECT 1 FROM nexus_messages WHERE conversation_id=? AND id=?",
                                (conversation_id, through_message_id)).fetchone() is None:
                raise PermissionError("message unavailable")
            previous = self._db.execute("SELECT through_message_id, stamp FROM nexus_conversation_summaries "
                                        "WHERE conversation_id=?", (conversation_id,)).fetchone()
            if previous is not None and previous[1] == raw_stamp and through_message_id < previous[0]:
                raise ValueError("summary cannot move backwards")
            self._db.execute("INSERT INTO nexus_conversation_summaries VALUES (?, ?, ?, ?) "
                             "ON CONFLICT(conversation_id) DO UPDATE SET through_message_id=excluded.through_message_id, "
                             "content=excluded.content, stamp=excluded.stamp",
                             (conversation_id, through_message_id, content, raw_stamp))

    def append(self, owner_id: str, workspace_id: str, conversation_id: str, role: str, content: str,
               *, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        owner, workspace = _scope(owner_id, workspace_id)
        if role not in ("user", "assistant"):
            raise ValueError("invalid message role")
        content = _text(content, "content", MAX_CONTENT)
        raw = _encode_metadata(metadata)
        now = _now()
        with self._transaction():
            conversation = self._require(owner, workspace, conversation_id)
            count = self._db.execute("SELECT count(*) FROM nexus_messages WHERE conversation_id=?",
                                     (conversation_id,)).fetchone()[0]
            if count >= MAX_MESSAGES:
                raise ValueError("message limit reached")
            cursor = self._db.execute("INSERT INTO nexus_messages(conversation_id, role, content, metadata, created_at) "
                                      "VALUES (?, ?, ?, ?, ?)", (conversation_id, role, content, raw, now))
            # A first message provides a deterministic, local title, not an LLM claim.
            title = conversation["title"]
            if count == 0 and role == "user" and title == DEFAULT_TITLE:
                title = " ".join(content.split())[:MAX_TITLE]
            self._db.execute("UPDATE nexus_conversations SET title=?, updated_at=? WHERE id=?",
                             (title, now, conversation_id))
            return {"id": cursor.lastrowid, "role": role, "content": content,
                    "metadata": json.loads(raw), "created_at": now}

    def append_turn(self, owner_id: str, workspace_id: str, conversation_id: str,
                    user_content: str, assistant_content: str, *,
                    metadata: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        """Atomically append a user/assistant pair, with metadata on the reply.

        If either write or a limit check fails, neither message nor title is
        committed. The caller must validate response and evidence beforehand.
        """
        owner, workspace = _scope(owner_id, workspace_id)
        user_content = _text(user_content, "content", MAX_CONTENT)
        assistant_content = _text(assistant_content, "content", MAX_CONTENT)
        raw = _encode_metadata(metadata)
        now = _now()
        with self._transaction():
            conversation = self._require(owner, workspace, conversation_id)
            count = self._db.execute("SELECT count(*) FROM nexus_messages WHERE conversation_id=?",
                                     (conversation_id,)).fetchone()[0]
            if count + 2 > MAX_MESSAGES:
                raise ValueError("message limit reached")
            user_cursor = self._db.execute("INSERT INTO nexus_messages(conversation_id, role, content, metadata, created_at) "
                                           "VALUES (?, ?, ?, ?, ?)",
                                           (conversation_id, "user", user_content, "{}", now))
            reply_cursor = self._db.execute("INSERT INTO nexus_messages(conversation_id, role, content, metadata, created_at) "
                                            "VALUES (?, ?, ?, ?, ?)",
                                            (conversation_id, "assistant", assistant_content, raw, now))
            title = conversation["title"]
            if count == 0 and title == DEFAULT_TITLE:
                title = " ".join(user_content.split())[:MAX_TITLE]
            self._db.execute("UPDATE nexus_conversations SET title=?, updated_at=? WHERE id=?",
                             (title, now, conversation_id))
            return ({"id": user_cursor.lastrowid, "role": "user", "content": user_content,
                     "metadata": {}, "created_at": now},
                    {"id": reply_cursor.lastrowid, "role": "assistant", "content": assistant_content,
                     "metadata": json.loads(raw), "created_at": now})
