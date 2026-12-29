"""Local LangGraph SQLite checkpointing for explicitly non-sensitive data.

Thread namespacing is not authentication or authorization. A checkpointer can
persist prompts and derived evidence in plaintext and must not be exposed to
untrusted clients. Host-owned policy must be checked separately.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3


def checkpoint_thread_id(owner_id: str, workspace_id: str, conversation_id: str, stamp: dict) -> str:
    """Bind graph state to host-selected owner, workspace and generation."""
    values = (owner_id, workspace_id, conversation_id)
    if any(not isinstance(value, str) or not value.strip() or len(value) > 256 for value in values):
        raise ValueError("invalid checkpoint scope")
    if (not isinstance(stamp, dict) or set(stamp) != {"namespace", "generation"} or
            not isinstance(stamp["namespace"], str) or not 1 <= len(stamp["namespace"]) <= 128 or
            type(stamp["generation"]) is not int or stamp["generation"] < 0):
        raise ValueError("invalid checkpoint generation")
    try:
        encoded = json.dumps([*values, stamp["namespace"], stamp["generation"]],
                             ensure_ascii=True, separators=(",", ":")).encode("ascii")
    except (UnicodeError, ValueError) as exc:
        raise ValueError("invalid checkpoint scope") from exc
    return hashlib.sha256(encoded).hexdigest()


class LocalCheckpointer:
    """Own a SQLite connection and LangGraph saver; never authenticate a user."""

    def __init__(self, path: str | Path) -> None:
        if not isinstance(path, (str, Path)) or not str(path).strip():
            raise ValueError("invalid checkpoint path")
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver
            from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
        except ImportError as exc:
            raise RuntimeError("LangGraph SQLite checkpoint dependency is not installed") from exc
        self._connection = sqlite3.connect(str(path), check_same_thread=False)
        self._connection.execute("PRAGMA secure_delete = ON")
        serializer = JsonPlusSerializer(allowed_msgpack_modules=[
            ("nexus.conversation.agent", "AgentResult"),
            ("nexus.conversation.agent", "Activity"),
            ("nexus.ai.pipeline", "GroundedClaim"),
            ("nexus.ai.retrieval", "SearchHit"),
            ("nexus.conversation.tools", "CandidateRequirementHit"),
            ("nexus.conversation.visuals", "DependencyVisual"),
            ("nexus.conversation.visuals", "VisualNode"),
            ("nexus.conversation.visuals", "VisualEdge"),
            ("nexus.core.models", "EvidenceSpan"),
        ])
        self.saver = SqliteSaver(self._connection, serde=serializer)

    def close(self) -> None:
        self._connection.close()
