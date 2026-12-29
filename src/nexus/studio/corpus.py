"""Local Studio corpus persistence; not an authorization boundary."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from nexus.conversation.versions import MAX_GENERATION
from nexus.local_lab import LocalLab


class LocalCorpusStore:
    """Persist the ordered, validated corpus and its generation in one transaction.

    The database is local plaintext. This assumes a single trusted Studio host;
    neither external database edits nor concurrent hosts are coordinated.
    """

    def __init__(self, path: Path) -> None:
        self._db = sqlite3.connect(str(path), timeout=5, isolation_level=None, check_same_thread=False)
        try:
            self._db.execute("BEGIN IMMEDIATE")
            self._db.execute("CREATE TABLE IF NOT EXISTS nexus_projects (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
            self._db.execute("CREATE TABLE IF NOT EXISTS nexus_project_corpus (project_id TEXT PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL)")
            self._db.execute("CREATE TABLE IF NOT EXISTS nexus_atlas_folders (project_id TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL, parent_id TEXT, PRIMARY KEY (project_id, id))")
            self._db.execute("CREATE TABLE IF NOT EXISTS nexus_atlas_folder_documents (project_id TEXT NOT NULL, document_id TEXT NOT NULL, folder_id TEXT NOT NULL, PRIMARY KEY (project_id, document_id))")
            self._db.execute("CREATE TABLE IF NOT EXISTS nexus_knowledge_index (project_id TEXT PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL)")
            self._db.execute("CREATE TABLE IF NOT EXISTS nexus_pending_index (project_id TEXT PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL)")
            self._db.execute("INSERT OR IGNORE INTO nexus_projects VALUES ('local', 'Projeto inicial')")
            self._db.execute("CREATE TABLE IF NOT EXISTS nexus_local_corpus (id INTEGER PRIMARY KEY CHECK (id = 1), payload TEXT NOT NULL, digest TEXT NOT NULL)")
            if self._db.execute("SELECT 1 FROM nexus_local_corpus WHERE id=1").fetchone() is None:
                payload = "[]"
                self._db.execute("INSERT INTO nexus_local_corpus VALUES (1, ?, ?)", (payload, self._digest(payload)))
                # Legacy histories refer to ephemeral sources that cannot be restored.
                self._advance()
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            self._db.close()
            raise

    @staticmethod
    def _digest(payload: str) -> str:
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @staticmethod
    def _serialize(lab: LocalLab) -> str:
        return json.dumps([[doc.name, doc.parsed.text, doc.node_id] for doc in lab._documents], ensure_ascii=False, separators=(",", ":"))

    def _advance(self, workspace: str = "local") -> None:
        row = self._db.execute("SELECT generation FROM nexus_workspace_versions WHERE owner_id='local' AND workspace_id=?", (workspace,)).fetchone()
        if row is None or row[0] >= MAX_GENERATION:
            raise ValueError("workspace generation unavailable")
        self._db.execute("UPDATE nexus_workspace_versions SET generation=generation+1 WHERE owner_id='local' AND workspace_id=?", (workspace,))

    def _row(self, workspace: str):
        if workspace == "local":
            return self._db.execute("SELECT payload, digest FROM nexus_local_corpus WHERE id=1").fetchone()
        return self._db.execute("SELECT payload, digest FROM nexus_project_corpus WHERE project_id=?", (workspace,)).fetchone()

    def _load_row(self, row) -> LocalLab:
        if row is None or not isinstance(row[0], str) or len(row[0].encode("utf-8")) > 6_100_000 or self._digest(row[0]) != row[1]:
            raise ValueError("invalid persisted corpus")
        data = json.loads(row[0])
        if not isinstance(data, list) or len(data) > 20:
            raise ValueError("invalid persisted corpus")
        lab = LocalLab()
        for index, item in enumerate(data):
            if not isinstance(item, list) or len(item) not in (2, 3):
                raise ValueError("invalid persisted corpus")
            # Legacy payloads have no logical identity. Derive one reproducibly
            # until the next ordinary corpus save persists it explicitly.
            node_id = item[2] if len(item) == 3 else str(uuid5(NAMESPACE_URL, f"nexus-local:{index}:{item[0]}:{item[1]}"))
            lab.add(item[0], item[1], node_id=node_id)
        return lab

    def load(self, workspace: str = "local") -> LocalLab:
        return self._load_row(self._row(workspace))

    def pending(self, workspace: str) -> LocalLab | None:
        row = self._db.execute("SELECT payload, digest FROM nexus_pending_index WHERE project_id=?", (workspace,)).fetchone()
        return None if row is None else self._load_row(row)

    def save_pending(self, lab: LocalLab, workspace: str) -> None:
        payload = self._serialize(lab)
        if not self.has_project(workspace):
            raise ValueError("Projeto indisponível.")
        self._db.execute("INSERT OR REPLACE INTO nexus_pending_index VALUES (?, ?, ?)",
                         (workspace, payload, self._digest(payload)))

    def save(self, lab: LocalLab, workspace: str = "local", *, knowledge: dict | None = None,
             pending: bool = False, graph_only: bool = False) -> bool:
        payload = self._serialize(lab)
        self._db.execute("BEGIN IMMEDIATE")
        try:
            row = self._row(workspace)
            if row is None or self._digest(row[0]) != row[1]:
                raise ValueError("invalid persisted corpus")
            # Intermediate graph revisions may seed the next incremental build,
            # but must never restore an older version of the library.
            changed = not graph_only and row[0] != payload
            if changed:
                if workspace == "local":
                    self._db.execute("UPDATE nexus_local_corpus SET payload=?, digest=? WHERE id=1", (payload, self._digest(payload)))
                else:
                    self._db.execute("UPDATE nexus_project_corpus SET payload=?, digest=? WHERE project_id=?", (payload, self._digest(payload), workspace))
                ids = {doc.node_id for doc in lab._documents}
                for (doc_id,) in self._db.execute("SELECT document_id FROM nexus_atlas_folder_documents WHERE project_id=?", (workspace,)).fetchall():
                    if doc_id not in ids:
                        self._db.execute("DELETE FROM nexus_atlas_folder_documents WHERE project_id=? AND document_id=?", (workspace, doc_id))
                self._advance(workspace)
            if not lab._documents and not graph_only and knowledge is None:
                self._db.execute("DELETE FROM nexus_pending_index WHERE project_id=?", (workspace,))
                self._db.execute("DELETE FROM nexus_knowledge_index WHERE project_id=?", (workspace,))
            elif pending:
                self.save_pending(lab, workspace)
            if knowledge is not None:
                graph_payload = json.dumps(knowledge, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                if len(graph_payload.encode("utf-8")) > 10_000_000:
                    raise ValueError("Índice de conhecimento excede o limite local.")
                self._db.execute("INSERT OR REPLACE INTO nexus_knowledge_index VALUES (?, ?, ?)",
                                 (workspace, graph_payload, self._digest(graph_payload)))
                self._db.execute("DELETE FROM nexus_pending_index WHERE project_id=? AND payload=?", (workspace, payload))
            self._db.execute("COMMIT")
            return changed
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    def knowledge(self, workspace: str) -> dict | None:
        row = self._db.execute("SELECT payload, digest FROM nexus_knowledge_index WHERE project_id=?", (workspace,)).fetchone()
        if row is None:
            return None
        if not isinstance(row[0], str) or self._digest(row[0]) != row[1] or len(row[0].encode("utf-8")) > 10_000_000:
            raise ValueError("Índice de conhecimento inválido.")
        result = json.loads(row[0])
        if not isinstance(result, dict):
            raise ValueError("Índice de conhecimento inválido.")
        return result

    def folder_state(self, workspace: str) -> dict:
        if not self.has_project(workspace):
            raise ValueError("Projeto indisponível.")
        folders = [{"id": row[0], "name": row[1], "parent_id": row[2]} for row in
                   self._db.execute("SELECT id, name, parent_id FROM nexus_atlas_folders WHERE project_id=? ORDER BY name COLLATE NOCASE, id", (workspace,))]
        assignments = {row[0]: row[1] for row in self._db.execute(
            "SELECT document_id, folder_id FROM nexus_atlas_folder_documents WHERE project_id=?", (workspace,))}
        return {"folders": folders, "assignments": assignments}

    def create_folder(self, workspace: str, name: object, parent_id: object = None) -> dict:
        import secrets
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100 or any(ord(c) < 32 for c in name):
            raise ValueError("Nome de pasta inválido.")
        name = name.strip()
        name.encode("utf-8", errors="strict")
        state = self.folder_state(workspace)
        if len(state["folders"]) >= 100:
            raise ValueError("Limite de pastas atingido.")
        if parent_id is not None and (not isinstance(parent_id, str) or parent_id not in {f["id"] for f in state["folders"]}):
            raise ValueError("Pasta pai indisponível.")
        if any(f["parent_id"] == parent_id and f["name"].casefold() == name.casefold() for f in state["folders"]):
            raise ValueError("Já existe uma pasta com esse nome neste nível.")
        folder = {"id": secrets.token_urlsafe(18), "name": name, "parent_id": parent_id}
        self._db.execute("INSERT INTO nexus_atlas_folders VALUES (?, ?, ?, ?)", (workspace, folder["id"], name, parent_id))
        return folder

    def move_document(self, workspace: str, document_id: object, folder_id: object) -> None:
        state = self.folder_state(workspace)
        if not isinstance(document_id, str) or document_id not in {d.node_id for d in self.load(workspace)._documents}:
            raise ValueError("Documento indisponível.")
        if folder_id is not None and (not isinstance(folder_id, str) or folder_id not in {f["id"] for f in state["folders"]}):
            raise ValueError("Pasta indisponível.")
        if folder_id is None:
            self._db.execute("DELETE FROM nexus_atlas_folder_documents WHERE project_id=? AND document_id=?", (workspace, document_id))
        else:
            self._db.execute("INSERT OR REPLACE INTO nexus_atlas_folder_documents VALUES (?, ?, ?)", (workspace, document_id, folder_id))

    def projects(self) -> list[dict[str, str]]:
        return [{"id": row[0], "name": row[1]} for row in self._db.execute("SELECT id, name FROM nexus_projects ORDER BY rowid")]

    def has_project(self, project_id: str) -> bool:
        return self._db.execute("SELECT 1 FROM nexus_projects WHERE id=?", (project_id,)).fetchone() is not None

    def create_project(self, name: object) -> str:
        import secrets
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise ValueError("Nome do projeto inválido (máximo 100 caracteres).")
        name = name.strip()
        name.encode("utf-8", errors="strict")
        project_id = secrets.token_urlsafe(18)
        self._db.execute("BEGIN IMMEDIATE")
        try:
            if self._db.execute("SELECT count(*) FROM nexus_projects").fetchone()[0] >= 100:
                raise ValueError("Limite de projetos atingido.")
            self._db.execute("INSERT INTO nexus_projects VALUES (?, ?)", (project_id, name))
            self._db.execute("INSERT INTO nexus_project_corpus VALUES (?, ?, ?)", (project_id, "[]", self._digest("[]")))
            self._db.execute("INSERT INTO nexus_workspace_versions VALUES (?, ?, ?, ?)", ("local", project_id, secrets.token_urlsafe(32), 0))
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        return project_id

    def delete_project(self, project_id: str) -> None:
        """Remove a project and its local contents in one database transaction."""
        if project_id == "local":
            raise ValueError("O projeto inicial não pode ser excluído.")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.execute("BEGIN IMMEDIATE")
        try:
            if not self.has_project(project_id):
                raise ValueError("Projeto indisponível.")
            self._db.execute("DELETE FROM nexus_conversations WHERE owner_id=? AND workspace_id=?", ("local", project_id))
            self._db.execute("DELETE FROM nexus_project_corpus WHERE project_id=?", (project_id,))
            self._db.execute("DELETE FROM nexus_atlas_folder_documents WHERE project_id=?", (project_id,))
            self._db.execute("DELETE FROM nexus_atlas_folders WHERE project_id=?", (project_id,))
            self._db.execute("DELETE FROM nexus_knowledge_index WHERE project_id=?", (project_id,))
            self._db.execute("DELETE FROM nexus_pending_index WHERE project_id=?", (project_id,))
            self._db.execute("DELETE FROM nexus_workspace_versions WHERE owner_id=? AND workspace_id=?", ("local", project_id))
            self._db.execute("DELETE FROM nexus_projects WHERE id=?", (project_id,))
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    def close(self) -> None:
        self._db.close()
