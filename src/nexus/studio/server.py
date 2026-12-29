"""Loopback-only local UI with bounded requests and same-origin checks."""
from __future__ import annotations

import argparse
import asyncio
import base64
import binascii
from contextlib import closing
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import hashlib
import os
from pathlib import Path
from queue import Queue, Empty
import re
import shutil
import secrets
import select
import socket
import sqlite3
import tempfile
from time import perf_counter
from collections.abc import Callable
from threading import Condition, Event, Thread, Timer, RLock
from urllib.parse import urlsplit

from nexus.local_lab import LocalLab
from nexus.ai.ollama import OllamaError, OllamaProvider
from nexus.ai.openrouter import OpenRouterError
from nexus.ai.pipeline import answer_question
from nexus.ai.retrieval import LexicalIndex, SemanticIndex
from nexus.ai.chatgpt import ChatGPTProvider
from nexus.ai.chatgpt_oauth import ChatGPTAuthManager, ChatGPTError
from nexus.ai.chatgpt_storage import ChatGPTCredentialStore, CredentialStoreError
from nexus.ai.codex_legacy import CodexLegacySession, CodexLegacyProvider, CodexLegacyError
from nexus.conversation.store import ConversationStore
from nexus.conversation.versions import WorkspaceVersions
from nexus.conversation.checkpoint import LocalCheckpointer, checkpoint_thread_id
from nexus.studio.corpus import LocalCorpusStore
from nexus.ingestion.files import MAX_FILE_BYTES, extract_file_text

ASSETS = Path(__file__).parent
# JSON may escape each byte of a text document as six ASCII characters.
MAX_BODY = 1_210_000
REQUEST_TIMEOUT_SECONDS = 5.0


def _activity_with_source_names(activity: dict, names: dict[str, str]) -> dict:
    """Resolve only source revisions actually reported by this activity."""
    result = dict(activity)
    revisions = result.pop("source_revision_ids", None)
    if revisions is None:
        return result
    if not isinstance(revisions, (list, tuple)) or len(revisions) > 10:
        raise ValueError("invalid activity sources")
    resolved = []
    unresolved = False
    for revision in revisions:
        if not isinstance(revision, str):
            raise ValueError("invalid activity source")
        name = names.get(revision)
        if not isinstance(name, str) or not name:
            unresolved = True
        elif name not in resolved:
            resolved.append(name)
    result["source_names"] = resolved
    if unresolved:
        result["sources_unresolved"] = True
    return result


class StudioServer(HTTPServer):
    def __init__(self, port: int, *, request_timeout: float = REQUEST_TIMEOUT_SECONDS, ai_provider=None,
                 ai_provider_name: str | None = None, ai_factory=None, ai_models: tuple[str, str] | None = None,
                 ai_timeout: float = 60.0, conversation_db: str | Path | None = None,
                 checkpoint_db: str | Path | None = None,
                 chatgpt_store_path: str | Path | None = None, chatgpt_manager=None,
                 knowledge_linking: bool = False):
        if isinstance(request_timeout, bool) or not isinstance(request_timeout, (int, float)) or not 0 < request_timeout <= 60:
            raise ValueError("request_timeout must be greater than zero and at most 60 seconds")
        if isinstance(ai_timeout, bool) or not isinstance(ai_timeout, (int, float)) or not 0 < ai_timeout <= 600:
            raise ValueError("ai_timeout must be greater than zero and at most 600 seconds")
        super().__init__(("127.0.0.1", port), Handler)
        self.lab = LocalLab()
        if type(knowledge_linking) is not bool:
            raise ValueError("knowledge_linking must be a boolean")
        self.knowledge_linking = knowledge_linking
        self.project_id = "local"
        self.token = secrets.token_urlsafe(32)
        self.request_timeout = request_timeout
        self.conversation_db = Path(conversation_db) if conversation_db is not None else None
        self.checkpoint_db = Path(checkpoint_db) if checkpoint_db is not None else None
        self.ai_provider = ai_provider
        if ai_provider_name not in (None, "ollama", "openrouter", "chatgpt"):
            raise ValueError("invalid AI provider name")
        self.ai_provider_name = ai_provider_name
        self.ai_factory = ai_factory
        self.ai_models = ai_models
        self.ai_timeout = float(ai_timeout)
        self._ai_providers = {ai_provider_name: ai_provider} if ai_provider is not None and ai_provider_name is not None else {}
        self.ai_embedding_provider = (ai_provider if ai_provider_name not in ("chatgpt", "codex_legacy") and callable(getattr(ai_provider, "embed", None))
                                      and (ai_provider_name != "openrouter" or
                                           bool(getattr(ai_provider, "embedding_model", None)))
                                      else None)
        self.chatgpt_catalog: list[dict[str, str]] = []
        self.chatgpt_provider: ChatGPTProvider | None = None
        self.chatgpt_manager: ChatGPTAuthManager | None = None
        self.chatgpt_error: str | None = None
        codex_parent = self.conversation_db.parent if self.conversation_db is not None else Path.cwd() / ".nexus-data"
        self.codex_legacy = CodexLegacySession(codex_parent / "codex-legacy")
        if chatgpt_manager is not None:
            self.chatgpt_manager = chatgpt_manager
        else:
            if chatgpt_store_path is not None:
                credential_path = Path(chatgpt_store_path)
            elif self.conversation_db is not None:
                credential_path = self.conversation_db.with_name("chatgpt-credentials.sqlite3")
            else:
                credential_path = Path.cwd() / ".nexus-data" / "chatgpt-credentials.sqlite3"
            try:
                self.chatgpt_manager = ChatGPTAuthManager(
                    ChatGPTCredentialStore(credential_path), timeout=min(20.0, self.ai_timeout)
                )
            except (CredentialStoreError, OSError, RuntimeError, ValueError) as exc:
                self.chatgpt_error = str(exc)
        preferred_provider = None
        if self.chatgpt_manager is not None:
            try:
                preferred_provider = self.chatgpt_manager.preferred_generation_provider()
            except (CredentialStoreError, OSError, RuntimeError, ValueError):
                preferred_provider = None
        if (ai_provider is None and ai_provider_name is None and self.chatgpt_manager is not None and
                preferred_provider in (None, "chatgpt")):
            try:
                profile = self.chatgpt_manager.active_profile()
                if (isinstance(profile, dict) and
                        self.chatgpt_manager._plan_allowed(profile) and
                        isinstance(profile.get("selected_model"), str)):
                    self.chatgpt_provider = ChatGPTProvider(
                        self.chatgpt_manager,
                        embedding_provider=lambda: self.ai_embedding_provider,
                        timeout=self.ai_timeout,
                    )
                    self.ai_provider = self.chatgpt_provider
                    self.ai_provider_name = "chatgpt"
                    self.ai_models = (profile["selected_model"], getattr(self.ai_embedding_provider, "embedding_model", None))
                    self._ai_providers["chatgpt"] = self.chatgpt_provider
            except (CredentialStoreError, OSError, RuntimeError, ValueError):
                # Keep the local Studio available; provider status exposes the
                # session issue and the user can reauthenticate explicitly.
                pass
        self.ai_catalog = None
        self.ai_index = None
        self._request_timer = None
        self.conversations = None
        self.workspace_versions = None
        self.local_checkpointer = None
        self.corpus_store = None
        self.knowledge = None
        self._index_lock = RLock()
        self._index_gate = Condition(self._index_lock)
        self._index_cancel: dict[Event, str] = {}
        self._codex_jobs: set[Event] = set()
        self._index_queue = Queue(maxsize=20)
        self._index_states = {}
        self._index_desired = {}
        self._index_worker = None
        self._index_stopping = False
        self._local_embedding_provider = None
        if self.knowledge_linking and self.ai_embedding_provider is None:
            self.use_local_embeddings()
        if self.conversation_db is not None:
            try:
                self.conversation_store()
                self.corpus_store = LocalCorpusStore(self.conversation_db)
                self.lab = self.corpus_store.load()
                self.knowledge = self.corpus_store.knowledge("local")
                if ai_provider is None and ai_provider_name is None:
                    self.restore_codex_selection()
            except BaseException:
                self.server_close()
                raise

    def save_codex_selection(self, model: str | None) -> None:
        """Persist only a model selection; credentials remain in the OS keyring."""
        if self.conversation_db is None:
            return
        with closing(sqlite3.connect(self.conversation_db, timeout=5)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS nexus_studio_preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            if model is None:
                db.execute("DELETE FROM nexus_studio_preferences WHERE key='codex_model'")
            else:
                if not isinstance(model, str) or not 1 <= len(model) <= 256:
                    raise ValueError("Modelo inválido.")
                db.execute("INSERT OR REPLACE INTO nexus_studio_preferences VALUES ('codex_model', ?)", (model,))

    def use_local_embeddings(self) -> None:
        """Supply local vectors when the connected chat provider has none."""
        if self._local_embedding_provider is None:
            from nexus.ai.local_embeddings import LocalEmbeddingProvider
            base = self.conversation_db.parent if self.conversation_db is not None else Path.cwd() / ".nexus-data"
            self._local_embedding_provider = LocalEmbeddingProvider(base / "embedding-models")
        self.ai_embedding_provider = self._local_embedding_provider
        if self.ai_models is not None and self.ai_provider_name in ("chatgpt", "codex_legacy"):
            self.ai_models = (self.ai_models[0], self._local_embedding_provider.embedding_model)

    def restore_codex_selection(self) -> None:
        if self.conversation_db is None:
            return
        with closing(sqlite3.connect(self.conversation_db, timeout=5)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS nexus_studio_preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            row = db.execute("SELECT value FROM nexus_studio_preferences WHERE key='codex_model'").fetchone()
        if row is None or not isinstance(row[0], str) or not 1 <= len(row[0]) <= 256:
            return
        # The saved preference is not proof of authentication. Consult the
        # managed runtime, which owns the credential and its current validity.
        self.ai_provider = None
        self.ai_provider_name = None
        self.ai_models = None
        try:
            if not self.codex_legacy.status().get("connected"):
                return
            self._ai_providers["codex_legacy"] = CodexLegacyProvider(
                self.codex_legacy, row[0], embedding_provider=lambda: self.ai_embedding_provider)
            self.activate_provider("codex_legacy")
        except (CodexLegacyError, OSError, ValueError):
            # Leave the preference intact so a transient keyring/runtime failure
            # can recover on the next launch without reauthentication.
            return

    def conversation_store(self) -> ConversationStore:
        if self.conversation_db is None:
            raise ValueError("Histórico de conversas não configurado.")
        if self.conversations is None:
            self.conversation_db.parent.mkdir(parents=True, exist_ok=True)
            store = ConversationStore(self.conversation_db)
            versions = None
            try:
                versions = WorkspaceVersions(self.conversation_db)
                versions.register("local", "local")
            except BaseException:
                if versions is not None:
                    versions.close()
                store.close()
                raise
            self.conversations, self.workspace_versions = store, versions
        return self.conversations

    def select_project(self, project_id: str) -> None:
        if self.corpus_store is None:
            if project_id != "local":
                raise ValueError("Projetos não disponíveis sem persistência.")
            return
        if not self.corpus_store.has_project(project_id):
            raise ValueError("Projeto indisponível.")
        with self._index_lock:
            if project_id != self.project_id:
                lab = self.corpus_store.load(project_id)
                self.lab = lab
                self.project_id = project_id
                self.ai_index = None
                self.knowledge = self.corpus_store.knowledge(project_id)

    def replace_corpus(self, replacement: LocalLab, *, force_index: bool = False) -> bool:
        """Publish a validated local corpus; changes invalidate derived history."""
        before = [(doc.name, doc.parsed.text) for doc in self.lab._documents]
        after = [(doc.name, doc.parsed.text) for doc in replacement._documents]
        changed = before != after
        if not changed and not force_index:
            return False
        if not replacement._documents and self.knowledge_linking:
            return self._clear_library(replacement)
        if not self.knowledge_linking:
            if self.corpus_store is not None:
                changed = self.corpus_store.save(replacement, self.project_id)
            elif self.workspace_versions is not None:
                self.workspace_versions.advance("local", self.project_id)
            if changed:
                self.lab = replacement
                self.ai_index = None
            return changed
        if not self.ai_ready():
            raise ValueError("Conecte o Codex ou ChatGPT e selecione um modelo antes de alterar as fontes.")
        if self.ai_embedding_provider is None:
            raise ValueError("Embeddings indisponíveis para indexar as fontes.")
        if self._request_timer is not None:
            self._request_timer.cancel()
        knowledge, old = self._build_knowledge(replacement, self.knowledge, self.knowledge_config(),
                                               self.ai_provider, self.ai_embedding_provider)
        staged = self._index_root() / knowledge["directory"]
        try:
            if self.corpus_store is not None:
                changed = self.corpus_store.save(replacement, self.project_id, knowledge=knowledge)
            elif self.workspace_versions is not None:
                self.workspace_versions.advance("local", self.project_id)
        except BaseException:
            shutil.rmtree(staged, ignore_errors=True)
            raise
        if changed or force_index:
            self.lab = replacement
            self.knowledge = knowledge
            self.ai_index = None
            if old is not None and old != staged:
                shutil.rmtree(old, ignore_errors=True)
        return changed

    def _index_root(self) -> Path:
        return ((self.conversation_db.parent if self.conversation_db is not None else Path(tempfile.gettempdir()))
                / "nexus-knowledge-index")

    def _build_knowledge(self, replacement: LocalLab, previous: dict | None, config: dict,
                         chat_provider: object, embedding_provider: object, *,
                         progress: Callable[[str, str | None, int, int], None] | None = None,
                         cancel: Event | None = None,
                         checkpoint: Callable[[], None] | None = None) -> tuple[dict, Path | None]:
        from nexus.atlas.light_index import update_graph
        root = self._index_root()
        root.mkdir(parents=True, exist_ok=True)
        previous = previous if isinstance(previous, dict) else None
        previous_docs = {}
        old = None
        if previous:
            directory = previous.get("directory")
            if not isinstance(directory, str) or not re.fullmatch(r"nexus-index-[A-Za-z0-9_-]+", directory):
                raise ValueError("Índice de conhecimento inválido.")
            old = root / directory
            if old.resolve().parent != root.resolve():
                raise ValueError("Índice de conhecimento inválido.")
        staged = Path(tempfile.mkdtemp(prefix="nexus-index-", dir=root))
        try:
            if previous and previous.get("config") == config:
                if old is None or not old.is_dir():
                    raise ValueError("Arquivos do índice de conhecimento indisponíveis.")
                shutil.copytree(old, staged, dirs_exist_ok=True)
                previous_docs = previous.get("graph", {}).get("documents", {})
                if not isinstance(previous_docs, dict):
                    raise ValueError("Índice de conhecimento inválido.")
            graph = asyncio.run(update_graph(staged, replacement._documents, previous_docs,
                                             chat_provider, embedding_provider, progress=progress, cancel=cancel, checkpoint=checkpoint))
            knowledge = {"directory": staged.name, "config": config, "graph": graph}
        except BaseException:
            shutil.rmtree(staged, ignore_errors=True)
            raise
        return knowledge, old

    def index_status(self, project: str | None = None) -> dict:
        with self._index_lock:
            project = project or self.project_id
            state = self._index_states.get(project)
            busy_elsewhere = any(key != project and item.get("state") in ("queued", "indexing")
                                 for key, item in self._index_states.items())
            if state is None and self.corpus_store is not None and self.corpus_store.pending(project) is not None:
                return {"state": "waiting", "queued": 0, "busy_elsewhere": busy_elsewhere}
            result = dict(state or {"state": "idle", "queued": 0})
            if self.knowledge_linking and project == self.project_id and self.lab._documents and result["state"] in ("idle", "ready"):
                current = self.knowledge_graph() is not None and self.knowledge.get("config") == self.knowledge_config()
                result["state"] = "ready" if current else "waiting"
            paused = result.pop("_paused", None)
            result.pop("_resume", None)
            started = result.pop("_started", None)
            if started is not None:
                result["elapsed_seconds"] = int((paused or perf_counter()) - started)
            return {**result, "busy_elsewhere": busy_elsewhere}

    def control_index(self, action: str) -> dict:
        with self._index_gate:
            status = self.index_status()["state"]
            state = self._index_states.get(self.project_id, {})
            if action in ("start", "retry") and status in ("waiting", "error"):
                if not self.ai_ready() or self.ai_embedding_provider is None:
                    raise ValueError("Conecte um modelo de IA para construir o Atlas.")
                self.enqueue_corpus(self.pending_lab(), force_index=True)
            elif action == "pause" and status in ("queued", "indexing"):
                state.update(_resume=status, _paused=perf_counter(), state="paused")
            elif action == "resume" and status == "paused":
                state["state"] = state.pop("_resume")
                duration = perf_counter() - state.pop("_paused")
                if "_started" in state:
                    state["_started"] += duration
                self._index_gate.notify_all()
            else:
                raise ValueError("Esta ação não está disponível no estado atual do Atlas.")
            return self.index_status()

    def _cancel_project_index(self, project: str) -> None:
        for cancel, owner in list(self._index_cancel.items()):
            if owner == project:
                cancel.set()
                self._index_cancel.pop(cancel)
                self._codex_jobs.discard(cancel)
        self._index_gate.notify_all()

    def pending_lab(self) -> LocalLab:
        with self._index_lock:
            desired = self._index_desired.get(self.project_id)
            if desired is None and self.corpus_store is not None:
                desired = self.corpus_store.pending(self.project_id)
            return desired if desired is not None else self.lab

    def _clear_library(self, replacement: LocalLab) -> bool:
        """Retire this project's graph and invalidate even jobs already in flight."""
        with self._index_lock:
            project = self.project_id
            changed = bool(self.lab._documents)
            if self.corpus_store is not None:
                self.corpus_store.save(replacement, project)
            elif changed and self.workspace_versions is not None:
                self.workspace_versions.advance("local", project)
            self._cancel_project_index(project)
            self._index_desired.pop(project, None)
            self._index_states.pop(project, None)
            old = self.knowledge.get("directory") if isinstance(self.knowledge, dict) else None
            self.lab, self.ai_index, self.knowledge = replacement, None, None
            if isinstance(old, str) and re.fullmatch(r"nexus-index-[A-Za-z0-9_-]+", old):
                root = self._index_root()
                path = root / old
                if path.resolve().parent == root.resolve():
                    shutil.rmtree(path, ignore_errors=True)
            return changed

    def enqueue_corpus(self, replacement: LocalLab, *, force_index: bool = False) -> bool:
        if not self.knowledge_linking:
            return self.replace_corpus(replacement, force_index=force_index)
        if not replacement._documents:
            return self._clear_library(replacement)
        can_build = force_index and self.ai_ready() and self.ai_embedding_provider is not None
        with self._index_lock:
            if self._index_stopping:
                raise ValueError("O Studio está sendo encerrado.")
            project = self.project_id
            current = self._index_desired.get(project, self.lab)
            if not force_index and [(d.name, d.parsed.text) for d in current._documents] == [(d.name, d.parsed.text) for d in replacement._documents]:
                return False
            state = self._index_states.get(project, {})
            if force_index and state.get("state") in ("queued", "indexing", "paused"):
                return False
            if can_build and self._index_queue.full():
                raise ValueError("Fila de indexação cheia; aguarde a conclusão.")
            if self.corpus_store is not None:
                self.corpus_store.save(replacement, project, pending=True)
            elif self.workspace_versions is not None and not force_index:
                self.workspace_versions.advance("local", project)
            self.lab, self.ai_index = replacement, None
            self._index_desired[project] = replacement
            if not can_build:
                self._cancel_project_index(project)
                self._index_states[project] = {"state": "waiting", "queued": 0}
                return True
            # All producers hold _index_lock between the capacity check and put.
            cancel = Event()
            self._index_cancel[cancel] = project
            if isinstance(self.ai_provider, CodexLegacyProvider):
                self._codex_jobs.add(cancel)
            job = (project, replacement, self.knowledge_config(), self.ai_provider, self.ai_embedding_provider, cancel)
            self._index_queue.put_nowait(job)
            self._index_states[project] = {"state": "queued", "queued": 1}
            if self._index_worker is None:
                self._index_worker = Thread(target=self._run_index_jobs, daemon=True, name="nexus-index-worker")
                self._index_worker.start()
        return True

    def _run_index_jobs(self) -> None:
        while True:
            try:
                project, replacement, config, chat, embedding, cancel = self._index_queue.get(timeout=.5)
            except Empty:
                with self._index_lock:
                    if self._index_stopping:
                        return
                continue
            store = None
            index_session = None
            staged = None

            def checkpoint() -> None:
                with self._index_gate:
                    while not cancel.is_set() and self._index_states[project]["state"] == "paused":
                        self._index_gate.wait(timeout=1)
                    if cancel.is_set():
                        raise RuntimeError("Indexação cancelada.")

            try:
                with self._index_lock:
                    if cancel not in self._index_cancel:
                        continue
                    checkpoint()
                    state = self._index_states[project]
                    if self._index_desired.get(project) is not replacement:
                        state["queued"] = max(0, state["queued"] - 1)
                        continue
                    state["state"] = "indexing"
                if self.conversation_db is not None:
                    store = LocalCorpusStore(self.conversation_db)
                    if not store.has_project(project):
                        raise ValueError("Projeto não está mais disponível.")
                    previous = store.knowledge(project)
                else:
                    with self._index_lock:
                        previous = self.knowledge
                def report(phase: str, name: str | None, position: int, total: int) -> None:
                    with self._index_lock:
                        checkpoint()
                        self._index_states[project].update(
                            phase=phase, document=name, position=position, total=total, _started=perf_counter()
                        )

                if isinstance(chat, CodexLegacyProvider):
                    if cancel.is_set():
                        raise CodexLegacyError("Sessão de indexação encerrada.")
                    if chat.session is self.codex_legacy and isinstance(chat.session, CodexLegacySession):
                        # A stream owns its transport lock for the entire turn.
                        # Use the same credential store, but a worker-owned RPC channel.
                        index_session = CodexLegacySession(chat.session.home, executable=chat.session.executable,
                                                           timeout=chat.session.timeout)
                        chat = CodexLegacyProvider(index_session, chat.chat_model,
                                                   embedding_provider=lambda: embedding, lifetime=cancel)
                report("preparing", None, 0, 0)
                knowledge, old = self._build_knowledge(replacement, previous, config, chat, embedding,
                                                       progress=report, cancel=cancel, checkpoint=checkpoint)
                staged = self._index_root() / knowledge["directory"]
                with self._index_lock:
                    checkpoint()
                    if self._index_stopping:
                        raise RuntimeError("Indexação interrompida pelo encerramento do Studio.")
                    if self._index_states[project]["state"] == "waiting":
                        shutil.rmtree(staged, ignore_errors=True)
                        continue
                    if store is not None:
                        store.save(replacement, project, knowledge=knowledge, graph_only=True)
                    if self.project_id == project:
                        self.knowledge = knowledge
                    state = self._index_states[project]
                    remaining = max(0, state["queued"] - 1)
                    state.clear()
                    state.update(queued=remaining, state="queued" if remaining else "ready")
                    if not state["queued"]:
                        self._index_desired.pop(project, None)
                staged = None
                if old is not None:
                    shutil.rmtree(old, ignore_errors=True)
            except Exception as exc:
                if staged is not None:
                    shutil.rmtree(staged, ignore_errors=True)
                with self._index_lock:
                    if cancel not in self._index_cancel:
                        continue
                    state = self._index_states[project]
                    if state["state"] == "waiting":
                        continue
                    remaining = max(0, state["queued"] - 1)
                    state.clear()
                    if not remaining and cancel.is_set():
                        state.update(queued=0, state="waiting")
                        continue
                    state.update(queued=remaining, state="queued" if remaining else "error")
                    state["error"] = (str(exc) if isinstance(exc, ValueError) else "Falha na indexação. Verifique o provider e tente novamente.")
            finally:
                with self._index_lock:
                    self._codex_jobs.discard(cancel)
                    self._index_cancel.pop(cancel, None)
                if index_session is not None:
                    index_session.close()
                if store is not None:
                    store.close()
                self._index_queue.task_done()

    def knowledge_config(self) -> dict:
        model = self.ai_models[0] if self.ai_models else getattr(self.ai_provider, "chat_model", "")
        return {"chat": str(model), "embedding": str(getattr(self.ai_embedding_provider, "embedding_model", "")),
                "provider": str(self.ai_provider_name)}

    def ensure_knowledge(self) -> None:
        if self.knowledge_linking and not self.lab._documents:
            pending = self.pending_lab()
            if not pending._documents:
                if self.knowledge is not None or self.index_status()["state"] != "idle":
                    self._clear_library(pending)
                return

    def graph_checkpoint(self, conversation_id: str, stamp: dict) -> dict:
        if self.checkpoint_db is None:
            return {}
        if self.local_checkpointer is None:
            try:
                self.checkpoint_db.parent.mkdir(parents=True, exist_ok=True)
                self.local_checkpointer = LocalCheckpointer(self.checkpoint_db)
            except RuntimeError as exc:
                raise ValueError("Dependências de checkpoint não instaladas; consulte o README.") from exc
        return {"checkpointer": self.local_checkpointer.saver,
                "thread_id": checkpoint_thread_id("local", self.project_id, conversation_id, stamp)}

    def server_close(self) -> None:
        with self._index_lock:
            self._index_stopping = True
            for cancel in self._index_cancel:
                cancel.set()
        if hasattr(self, "codex_legacy"):
            self.codex_legacy.close()
        if self.chatgpt_manager is not None:
            try:
                self.chatgpt_manager.close()
            except (OSError, RuntimeError):
                pass
        if self.corpus_store is not None:
            self.corpus_store.close()
            self.corpus_store = None
        if self.local_checkpointer is not None:
            self.local_checkpointer.close()
            self.local_checkpointer = None
        if self.workspace_versions is not None:
            self.workspace_versions.close()
            self.workspace_versions = None
        if self.conversations is not None:
            self.conversations.close()
            self.conversations = None
        super().server_close()

    def corpus_fingerprint(self) -> str:
        revisions = sorted(doc.parsed.revision_id for doc in self.lab._documents)
        return hashlib.sha256(json.dumps(revisions, ensure_ascii=True).encode("ascii")).hexdigest()

    def knowledge_graph(self) -> dict | None:
        if not isinstance(self.knowledge, dict):
            return None
        graph = self.knowledge.get("graph")
        expected = {doc.node_id: doc.parsed.content_sha256 for doc in self.lab._documents}
        if not isinstance(graph, dict) or graph.get("documents") != expected:
            return None
        return graph

    def finish_request(self, request: socket.socket, client_address: object) -> None:
        """Bound total connection handling, including a slow header or body.

        A per-read socket timeout alone can be reset indefinitely by a slow
        sender. The timer interrupts the socket after an absolute deadline.
        This limits one connection; it is not protection against a flood.
        """
        def interrupt() -> None:
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        request.settimeout(self.request_timeout)
        timer = Timer(self.request_timeout, interrupt)
        timer.daemon = True
        self._request_timer = timer
        timer.start()
        try:
            super().finish_request(request, client_address)
        except (ConnectionError, TimeoutError, OSError):
            # A disconnected or timed-out peer must not stop the local service.
            pass
        finally:
            timer.cancel()
            self._request_timer = None

    def semantic_index(self):
        if not self.ai_ready():
            raise ValueError("IA não configurada no servidor.")
        self.ensure_knowledge()
        if self.knowledge_linking and self.index_status()["state"] in ("queued", "indexing", "paused", "waiting", "error"):
            return LexicalIndex.build([doc.parsed for doc in self.lab._documents])
        if self.ai_index is None:
            # LocalLab is an in-memory host-only workspace; never expose its
            # internals to clients. Changes invalidate the cached index.
            documents = [doc.parsed for doc in self.lab._documents]
            embedding_provider = self.ai_embedding_provider
            if (embedding_provider is None and self.ai_provider_name not in ("chatgpt", "codex_legacy") and
                    callable(getattr(self.ai_provider, "embed", None))):
                # Retain compatibility for hosts that supply a combined
                # generation/embedding provider directly.
                embedding_provider = self.ai_provider
            if embedding_provider is None:
                self.ai_index = LexicalIndex.build(documents)
            else:
                self.ai_index = SemanticIndex.build(documents, embedding_provider)
        return self.ai_index

    def ai_ready(self) -> bool:
        if self.ai_provider_name == "openrouter":
            return self.ai_provider is not None and self.ai_models is not None
        if self.ai_provider_name == "chatgpt":
            if self.chatgpt_manager is None or self.chatgpt_provider is None:
                return False
            profile = self.chatgpt_manager.active_profile()
            return (isinstance(profile, dict) and
                    self.chatgpt_manager._plan_allowed(profile) and
                    bool(profile.get("selected_model")))
        return self.ai_provider is not None

    def activate_provider(self, name: str) -> None:
        if name == "chatgpt":
            if self.chatgpt_manager is None:
                raise ValueError(self.chatgpt_error or "Secure ChatGPT credential storage is unavailable.")
            if self.chatgpt_provider is None:
                self.chatgpt_provider = ChatGPTProvider(
                    self.chatgpt_manager,
                    embedding_provider=lambda: self.ai_embedding_provider,
                    timeout=self.ai_timeout,
                )
            self._ai_providers["chatgpt"] = self.chatgpt_provider
        provider = self._ai_providers.get(name)
        if provider is None:
            raise ValueError("Provider is not configured.")
        if name not in ("ollama", "openrouter", "chatgpt", "codex_legacy"):
            raise ValueError("invalid provider")
        if self.knowledge_linking and name in ("chatgpt", "codex_legacy"):
            self.use_local_embeddings()
        self.ai_provider = provider
        self.ai_provider_name = name
        if (name in ("ollama", "openrouter") and callable(getattr(provider, "embed", None)) and
                (name != "openrouter" or bool(getattr(provider, "embedding_model", None)))):
            self.ai_embedding_provider = provider
        if name == "chatgpt":
            profile = self.chatgpt_manager.active_profile()
            model = profile.get("selected_model") if isinstance(profile, dict) else None
            self.ai_models = (model, getattr(self.ai_embedding_provider, "embedding_model", None)) if model else None
        elif name == "codex_legacy":
            self.ai_models = (provider.chat_model, getattr(self.ai_embedding_provider, "embedding_model", None))
        else:
            provider_model = getattr(provider, "chat_model", None)
            embedding_model = getattr(provider, "embedding_model", None)
            self.ai_models = ((provider_model, embedding_model)
                              if isinstance(provider_model, str) and isinstance(embedding_model, str) else None)
        self.ai_index = None


class Handler(BaseHTTPRequestHandler):
    server: StudioServer

    def log_message(self, format: str, *args: object) -> None:
        # Queries, document contents, and credentials must not appear in logs.
        pass

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "") == f"127.0.0.1:{self.server.server_port}"

    def _send(self, code: int, payload: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, code: int, value: object) -> None:
        self._send(code, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    @staticmethod
    def _safe_catalog(items):
        if not isinstance(items, list) or len(items) > 5000:
            raise ValueError("invalid catalog")
        seen = set()
        result = []
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("invalid catalog")
            ident, name = item.get("id"), item.get("name")
            if (not isinstance(ident, str) or not ident.strip() or len(ident) > 256 or
                    not isinstance(name, str) or not name.strip() or len(name) > 512 or ident in seen):
                raise ValueError("invalid catalog")
            seen.add(ident)
            result.append({"id": ident, "name": name})
        return result

    @staticmethod
    def _conversation_error_message(exc: Exception) -> str:
        if isinstance(exc, CodexLegacyError):
            return str(exc)
        if isinstance(exc, ChatGPTError):
            if exc.code == "subscription_sharing_usage_limit_exceeded" or exc.status_code == 429:
                return "O limite de uso do ChatGPT para esta conexão foi atingido. A operação foi pausada; consulte ChatGPT → Configurações → Uso antes de tentar novamente."
            if exc.code == "subscription_sharing_usage_unavailable":
                return "A disponibilidade de uso do ChatGPT não pôde ser confirmada. Seus dados de conexão foram preservados; tente novamente mais tarde."
            if exc.code == "subscription_sharing_user_not_eligible":
                return "Esta conta ou workspace não está elegível para uso do plano ChatGPT neste aplicativo."
            if exc.code == "plan_consent_required":
                return "Entre com ChatGPT e autorize separadamente o uso do plano para habilitar inferência."
            if exc.code == "reauth_required" or exc.status_code == 401:
                return "A conexão ChatGPT expirou. Reautentique a conta em Provedores de IA."
            if exc.code == "embedding_provider_required":
                return "A busca usará somente texto até configurar um provider separado de embeddings."
            if exc.status_code in (400, 404, 422):
                return "ChatGPT recusou o modelo ou um parâmetro não disponível neste fluxo. Atualize o catálogo ou escolha outro modelo."
            if exc.status_code is not None and exc.status_code >= 500:
                return "O serviço ChatGPT está temporariamente indisponível. Tente novamente mais tarde."
            return "A chamada ChatGPT não foi concluída. Confira a conexão, a autorização do plano e o modelo selecionado."
        if isinstance(exc, OpenRouterError):
            status = exc.status_code
            if status in (401, 403):
                return "O OpenRouter recusou a chave da API. Confira a chave no painel de modelos."
            if status == 402:
                return "O OpenRouter recusou a chamada por limite de créditos ou saldo da conta."
            if status == 429:
                return "O OpenRouter limitou esta chamada. Aguarde um pouco ou escolha outro modelo."
            if status in (400, 404, 422):
                return "O OpenRouter recusou o modelo ou os parâmetros. Escolha um modelo que aceite respostas JSON estruturadas."
            if status is not None and status >= 500:
                return "O OpenRouter está temporariamente indisponível. Tente novamente mais tarde."
            return "O OpenRouter não retornou uma resposta válida. Tente novamente ou escolha outro modelo."
        if isinstance(exc, OllamaError):
            return "O Ollama não concluiu a resposta. Verifique se o servidor e os modelos estão disponíveis."
        if isinstance(exc, RuntimeError) and str(exc) == "LangGraph is not installed; install the optional conversation dependencies":
            return "LangGraph não instalado; consulte o README para instalar as dependências opcionais."
        if isinstance(exc, ValueError):
            # Report a safe code location, never exception text, source text or credentials.
            trace = exc.__traceback__
            location = None
            while trace is not None:
                filename = Path(trace.tb_frame.f_code.co_filename)
                if "nexus" in filename.parts:
                    location = f"{filename.name}:{trace.tb_lineno}"
                trace = trace.tb_next
            suffix = f" Código: {location}." if location else ""
            return "Não foi possível concluir a consulta por uma falha de validação." + suffix
        if isinstance(exc, ImportError):
            return "Falta uma dependência necessária para concluir a conversa. Consulte as dependências opcionais no README."
        return "Não foi possível concluir a resposta. Verifique o provider e as dependências."

    def do_GET(self) -> None:
        if not self._host_ok():
            self._json(403, {"error": "Host inválido."})
            return
        path = urlsplit(self.path).path
        if path.startswith("/api/"):
            try:
                self.server.select_project(self.headers.get("X-Nexus-Project", "local"))
            except (ValueError, sqlite3.Error):
                self._json(404, {"error": "Projeto indisponível."})
                return
        assets = {"/": ("chat.html", "text/html; charset=utf-8"),
                  "/fontes": ("chat.html", "text/html; charset=utf-8"),
                  "/mapa": ("chat.html", "text/html; charset=utf-8"),
                  "/lab": ("index.html", "text/html; charset=utf-8"),
                  "/chat.js": ("chat.js", "text/javascript; charset=utf-8"),
                  "/atlas.js": ("atlas.js", "text/javascript; charset=utf-8"),
                  "/atlas-renderer.js": ("atlas-renderer.js", "text/javascript; charset=utf-8"),
                    "/atlas-neural.js": ("atlas-neural.js", "text/javascript; charset=utf-8"),
                  "/atlas-worker.js": ("atlas-worker.js", "text/javascript; charset=utf-8"),
                  "/atlas-bubbles-worker.js": ("atlas-bubbles-worker.js", "text/javascript; charset=utf-8"),
                  "/bubblesets.vendor.js": ("bubblesets.vendor.js", "text/javascript; charset=utf-8"),
                  "/atlas-physics.js": ("atlas-physics.js", "text/javascript; charset=utf-8"),
                  "/files.js": ("files.js", "text/javascript; charset=utf-8"),
                  "/atlas.css": ("atlas.css", "text/css; charset=utf-8"),
                  "/frog.js": ("frog.js", "text/javascript; charset=utf-8"),
                  "/frog-knowledge.png": ("frog-knowledge.png", "image/png"),
                  "/chat.css": ("chat.css", "text/css; charset=utf-8"),
                  "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                  "/style.css": ("style.css", "text/css; charset=utf-8")}
        if path == "/api/projects":
            if not secrets.compare_digest(self.headers.get("X-Nexus-Token", ""), self.server.token):
                self._json(403, {"error": "Solicitação não autorizada."})
                return
            self._json(200, {"projects": self.server.corpus_store.projects() if self.server.corpus_store else [{"id": "local", "name": "Projeto inicial"}]})
        elif path == "/api/session":
            self.server.ensure_knowledge()
            self._json(200, {"token": self.server.token, "documents": self.server.lab.documents(),
                             "corpus_fingerprint": self.server.corpus_fingerprint(),
                             "ai_enabled": self.server.ai_ready(), "ai_provider": self.server.ai_provider_name,
                             "ai_models": self.server.ai_models,
                             "indexing": self.server.index_status(),
                             "api_key_configured": "openrouter" in self.server._ai_providers,
                             "ai_providers": sorted((*self.server._ai_providers.keys(),
                                                      *(('chatgpt',) if self.server.chatgpt_manager is not None else ()))),
                             "embedding_mode": ("local" if self.server.ai_embedding_provider is self.server._local_embedding_provider and self.server.ai_embedding_provider is not None else "lexical" if self.server.ai_embedding_provider is None else "vector"),
                             "embedding_model": getattr(self.server.ai_embedding_provider, "embedding_model", None)})
        elif path == "/api/index/status":
            if not secrets.compare_digest(self.headers.get("X-Nexus-Token", ""), self.server.token):
                self._json(403, {"error": "Solicitação não autorizada."})
                return
            self._json(200, self.server.index_status())
        elif path == "/api/chatgpt/status":
            if not secrets.compare_digest(self.headers.get("X-Nexus-Token", ""), self.server.token):
                self._json(403, {"error": "Solicitação não autorizada."})
                return
            manager = self.server.chatgpt_manager
            if manager is None:
                self._json(200, {"available": False, "error": self.server.chatgpt_error,
                                 "accounts": [], "active_profile_id": None, "models": []})
                return
            try:
                state = manager.accounts()
                self._json(200, {"available": True, **state,
                                 "models": list(self.server.chatgpt_catalog),
                                 "active_provider": self.server.ai_provider_name,
                                 "embedding_provider": ("local text search" if self.server.ai_embedding_provider is None
                                                        else getattr(self.server.ai_embedding_provider,
                                                                     "embedding_model", "configured"))})
            except (CredentialStoreError, OSError, RuntimeError):
                self._json(503, {"error": "Não foi possível ler as conexões ChatGPT protegidas."})
        elif re.fullmatch(r"/api/chatgpt/attempt/[A-Za-z0-9_-]{1,128}", path):
            if not secrets.compare_digest(self.headers.get("X-Nexus-Token", ""), self.server.token):
                self._json(403, {"error": "Solicitação não autorizada."})
                return
            manager = self.server.chatgpt_manager
            if manager is None:
                self._json(503, {"error": self.server.chatgpt_error or "Integração ChatGPT indisponível."})
            else:
                self._json(200, manager.attempt_status(path.rsplit("/", 1)[1]))
        elif path == "/api/suggestions":
            if not secrets.compare_digest(self.headers.get("X-Nexus-Token", ""), self.server.token):
                self._json(403, {"error": "Solicitação não autorizada."})
                return
            candidates = self.server.lab.requirement_candidates()["candidates"]
            actions = list(dict.fromkeys(item["action"] for item in candidates))[:3]
            self._json(200, {"suggestions": [f"Quais requisitos candidatos existem para {action}?" for action in actions]})
        elif path == "/api/conversations" or re.fullmatch(r"/api/conversations/[A-Za-z0-9_-]{1,128}", path):
            if not secrets.compare_digest(self.headers.get("X-Nexus-Token", ""), self.server.token):
                self._json(403, {"error": "Solicitação não autorizada."})
                return
            try:
                store = self.server.conversation_store()
                if path == "/api/conversations":
                    result = {"conversations": store.list("local", self.server.project_id)}
                else:
                    result = store.get("local", self.server.project_id, path.rsplit("/", 1)[1])
                    fingerprint = self.server.corpus_fingerprint()
                    for item in result["messages"]:
                        if item["role"] == "assistant" and (
                                item["metadata"].get("corpus_fingerprint") != fingerprint or
                                not self.server.workspace_versions.is_current(
                                    "local", self.server.project_id, item["metadata"].get("workspace_version"))):
                            # A cached answer can contain evidence no longer in
                            # the current workspace. Do not disclose its text,
                            # citations, counts, or tool trace after invalidation.
                            item["content"] = "Resposta anterior indisponível porque as fontes do workspace mudaram."
                            item["metadata"] = {"stale": True}
                self._json(200, result)
            except PermissionError:
                self._json(404, {"error": "Conversa indisponível."})
            except (OSError, sqlite3.Error, ValueError):
                self._json(500, {"error": "Não foi possível acessar o histórico."})
        elif path in assets:
            filename, kind = assets[path]
            self._send(200, (ASSETS / filename).read_bytes(), kind)
        else:
            self._json(404, {"error": "Não encontrado."})

    def do_POST(self) -> None:
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if (not self._host_ok() or self.headers.get("Origin") != origin or
                not secrets.compare_digest(self.headers.get("X-Nexus-Token", ""), self.server.token)):
            self._json(403, {"error": "Solicitação não autorizada."})
            return
        try:
            self.server.select_project(self.headers.get("X-Nexus-Project", "local"))
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Content-Type deve ser application/json.")
            length = int(self.headers.get("Content-Length", "-1"))
            max_body = ((MAX_FILE_BYTES + 2) // 3 * 4 + 4096) if self.path == "/api/parse-file" else MAX_BODY
            if length < 0 or length > max_body:
                raise ValueError("Tamanho de solicitação inválido.")
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("Objeto JSON esperado.")
            conversation_route = re.fullmatch(r"/api/conversations/([A-Za-z0-9_-]{1,128})/(rename|delete|branch|turn|stream)", self.path)
            if self.path == "/api/projects":
                if self.server.corpus_store is None:
                    raise ValueError("Projetos exigem persistência configurada.")
                result = {"id": self.server.corpus_store.create_project(body.get("name"))}
            elif self.path == "/api/projects/delete":
                project_id = body.get("project_id")
                if (not isinstance(project_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", project_id)
                        or project_id == "local" or self.server.corpus_store is None
                        or not self.server.corpus_store.has_project(project_id)):
                    raise ValueError("Projeto indisponível ou protegido.")
                if self.server.index_status(project_id).get("state") in ("queued", "indexing", "paused"):
                    raise ValueError("Aguarde a indexação terminar antes de excluir o projeto.")
                store = self.server.conversation_store()
                threads = [thread for conversation in store.list("local", project_id)
                           for thread in store.checkpoint_threads("local", project_id, conversation["id"])]
                if threads:
                    if self.server.checkpoint_db is None or not self.server.checkpoint_db.exists():
                        raise ValueError("Banco de checkpoints indisponível; projeto não foi excluído.")
                    if self.server.local_checkpointer is None:
                        try:
                            self.server.local_checkpointer = LocalCheckpointer(self.server.checkpoint_db)
                        except RuntimeError as exc:
                            raise ValueError("Dependências de checkpoint indisponíveis; projeto não foi excluído.") from exc
                    for thread_id in threads:
                        self.server.local_checkpointer.saver.delete_thread(thread_id)
                self.server.corpus_store.delete_project(project_id)
                if self.server.project_id == project_id:
                    self.server.project_id = "local"
                    self.server.lab = self.server.corpus_store.load("local")
                    self.server.knowledge = self.server.corpus_store.knowledge("local")
                    self.server.ai_index = None
                result = {"ok": True}
            elif self.path == "/api/conversations":
                result = {"id": self.server.conversation_store().create("local", self.server.project_id)}
            elif conversation_route:
                conversation_id, action = conversation_route.groups()
                store = self.server.conversation_store()
                if action == "rename":
                    store.rename("local", self.server.project_id, conversation_id, body.get("title"))
                    result = {"ok": True}
                elif action == "branch":
                    branch_id, original = store.branch("local", self.server.project_id, conversation_id,
                                                       body.get("message_id"), mode=body.get("mode"))
                    result = {"id": branch_id, "message": original}
                elif action == "delete":
                    threads = store.checkpoint_threads("local", self.server.project_id, conversation_id)
                    if threads:
                        if self.server.checkpoint_db is None or not self.server.checkpoint_db.exists():
                            raise ValueError("Banco de checkpoints indisponível; conversa não foi excluída.")
                        saver = self.server.graph_checkpoint(conversation_id,
                                    self.server.workspace_versions.current("local", self.server.project_id))["checkpointer"]
                        for thread_id in threads:
                            saver.delete_thread(thread_id)
                    store.delete("local", self.server.project_id, conversation_id)
                    result = {"ok": True}
                elif action == "stream":
                    self.server._request_timer.cancel()
                    self._conversation_stream(store, conversation_id, body.get("message"), body.get("attachments", []))
                    return
                else:
                    self.server._request_timer.cancel()
                    result = self._conversation_turn(store, conversation_id, body.get("message"), body.get("attachments", []))
            elif self.path == "/api/demo":
                replacement = LocalLab()
                replacement.load_demo()
                # A repeated demo load should keep document identities and the
                # corresponding history generation when its contents are unchanged.
                current = [(doc.name, doc.parsed.text) for doc in self.server.lab._documents]
                incoming = [(doc.name, doc.parsed.text) for doc in replacement._documents]
                if current != incoming:
                    self.server.enqueue_corpus(replacement)
                result = {"documents": self.server.lab.documents(), "indexing": self.server.index_status()}
            elif self.path == "/api/parse-file":
                encoded = body.get("data")
                if not isinstance(encoded, str) or len(encoded) > ((MAX_FILE_BYTES + 2) // 3 * 4):
                    raise ValueError("Arquivo inválido ou maior que 5 MB.")
                try:
                    raw = base64.b64decode(encoded, validate=True)
                except (ValueError, binascii.Error) as exc:
                    raise ValueError("Conteúdo de arquivo inválido.") from exc
                result = {"text": extract_file_text(body.get("name"), raw)}
            elif self.path == "/api/documents/view":
                revision_id = body.get("revision_id")
                if not isinstance(revision_id, str) or not re.fullmatch(r"[0-9a-f]{64}", revision_id):
                    raise ValueError("Documento indisponível.")
                matches = [doc for doc in self.server.lab._documents if doc.parsed.revision_id == revision_id]
                if len(matches) != 1:
                    raise ValueError("Documento indisponível no projeto atual.")
                doc = matches[0]
                result = {"name": doc.name, "text": doc.parsed.text, "revision_id": revision_id}
            elif self.path == "/api/documents/remove":
                revision_id = body.get("revision_id")
                fingerprint = body.get("corpus_fingerprint")
                if (not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint) or
                        not secrets.compare_digest(fingerprint, self.server.corpus_fingerprint())):
                    raise ValueError("A lista de fontes mudou. Atualize e tente novamente.")
                if not isinstance(revision_id, str) or not re.fullmatch(r"[0-9a-f]{64}", revision_id):
                    raise ValueError("Documento inválido.")
                matches = [doc for doc in self.server.lab._documents if doc.parsed.revision_id == revision_id]
                if len(matches) != 1:
                    raise ValueError("Documento não encontrado. Atualize a lista de fontes.")
                replacement = LocalLab()
                for doc in self.server.pending_lab()._documents:
                    if doc.node_id != matches[0].node_id:
                        replacement.add(doc.name, doc.parsed.text, node_id=doc.node_id)
                self.server.enqueue_corpus(replacement)
                result = {"documents": self.server.lab.documents(),
                          "corpus_fingerprint": self.server.corpus_fingerprint(), "indexing": self.server.index_status()}
            elif self.path == "/api/documents":
                replacement = LocalLab()
                for doc in self.server.pending_lab()._documents:
                    replacement.add(doc.name, doc.parsed.text, node_id=doc.node_id)
                result = replacement.add(body.get("name"), body.get("text"))
                self.server.enqueue_corpus(replacement)
                result["indexing"] = self.server.index_status()
            elif self.path == "/api/documents/replace":
                node_id, fingerprint = body.get("node_id"), body.get("corpus_fingerprint")
                if (not isinstance(fingerprint, str) or not secrets.compare_digest(fingerprint, self.server.corpus_fingerprint()) or
                        not isinstance(node_id, str)):
                    raise ValueError("A lista de fontes mudou. Atualize e tente novamente.")
                matches = [doc for doc in self.server.lab._documents if doc.node_id == node_id]
                if len(matches) != 1:
                    raise ValueError("Documento indisponível.")
                replacement = LocalLab()
                result = None
                for doc in self.server.pending_lab()._documents:
                    if doc.node_id == node_id:
                        result = replacement.add(body.get("name", doc.name), body.get("text"), node_id=node_id)
                    else:
                        replacement.add(doc.name, doc.parsed.text, node_id=doc.node_id)
                if result is None:
                    raise ValueError("Documento já removido da fila de indexação.")
                self.server.enqueue_corpus(replacement)
                result["indexing"] = self.server.index_status()
            elif self.path in ("/api/index/start", "/api/index/pause", "/api/index/resume", "/api/index/retry"):
                result = {"indexing": self.server.control_index(self.path.rsplit("/", 1)[1])}
            elif self.path == "/api/search":
                result = self.server.lab.search(body.get("query"), body.get("limit", 5), strategy=body.get("strategy", "lexical_overlap"))
            elif self.path == "/api/compare":
                # HTTPServer handles this request synchronously, so the corpus
                # cannot be replaced through another request between searches.
                query, limit = body.get("query"), body.get("limit", 5)
                result = {"searches": [self.server.lab.search(query, limit, strategy=strategy)
                                       for strategy in ("lexical_overlap", "bm25")]}
            elif self.path == "/api/candidates":
                result = self.server.lab.requirement_candidates()
            elif self.path == "/api/atlas":
                self.server.ensure_knowledge()
                result = self.server.lab.atlas_snapshot()
                graph = self.server.knowledge_graph()
                if graph is not None:
                    from nexus.core.models import EvidenceSpan
                    from nexus.ingestion.text import verify_span
                    parsed = {doc.parsed.revision_id: doc for doc in self.server.lab._documents}
                    def display(row):
                        evidence = []
                        for item in row.get("evidence", []):
                            try:
                                span = EvidenceSpan(**item)
                                doc = parsed.get(span.document_revision_id)
                                if doc is not None and verify_span(doc.parsed, span):
                                    evidence.append({"span": item, "document": doc.name, "document_id": doc.node_id,
                                                     "text": doc.parsed.text[span.start:span.end]})
                            except (TypeError, ValueError):
                                continue
                        return {**row, "evidence": evidence}
                    graph = {**graph, "nodes": [display(row) for row in graph.get("nodes", [])],
                             "edges": [display(row) for row in graph.get("edges", [])]}
                result["knowledge_graph"] = graph
                result["indexing"] = self.server.index_status()
                result["organization"] = (self.server.corpus_store.folder_state(self.server.project_id)
                                          if self.server.corpus_store else {"folders": [], "assignments": {}})
                result["folders_available"] = self.server.corpus_store is not None
            elif self.path == "/api/atlas/folders/create":
                if self.server.corpus_store is None:
                    raise ValueError("Pastas exigem persistência configurada.")
                result = self.server.corpus_store.create_folder(self.server.project_id, body.get("name"), body.get("parent_id"))
            elif self.path == "/api/atlas/folders/move":
                if self.server.corpus_store is None:
                    raise ValueError("Pastas exigem persistência configurada.")
                self.server.corpus_store.move_document(self.server.project_id, body.get("document_id"), body.get("folder_id"))
                result = {"ok": True}
            elif self.path in ("/api/codex-legacy/connect", "/api/codex-legacy/status",
                               "/api/codex-legacy/disconnect", "/api/codex-legacy/models",
                               "/api/codex-legacy/select"):
                self.server._request_timer.cancel()
                try:
                    if self.path.endswith("/connect"):
                        result = self.server.codex_legacy.connect()
                    elif self.path.endswith("/status"):
                        result = self.server.codex_legacy.status()
                    elif self.path.endswith("/models"):
                        if not self.server.codex_legacy.status()["connected"]:
                            raise CodexLegacyError("Conecte uma conta Codex primeiro.")
                        self.server.codex_legacy_catalog = self.server.codex_legacy.models()
                        result = {"models": self.server.codex_legacy_catalog}
                    elif self.path.endswith("/select"):
                        model = body.get("model")
                        if not self.server.codex_legacy.status()["connected"]:
                            raise CodexLegacyError("Conecte uma conta Codex primeiro.")
                        if not isinstance(model, str) or not any(item["id"] == model for item in getattr(self.server, "codex_legacy_catalog", [])):
                            raise ValueError("Atualize o catálogo e selecione um modelo listado.")
                        provider = CodexLegacyProvider(self.server.codex_legacy, model,
                                                       embedding_provider=lambda: self.server.ai_embedding_provider)
                        self.server.save_codex_selection(model)
                        self.server._ai_providers["codex_legacy"] = provider
                        self.server.activate_provider("codex_legacy")
                        result = {"ai_enabled": True, "ai_provider": "codex_legacy", "model": model}
                    else:
                        with self.server._index_lock:
                            for cancel in self.server._codex_jobs:
                                cancel.set()
                        self.server.codex_legacy.disconnect()
                        self.server.save_codex_selection(None)
                        self.server._ai_providers.pop("codex_legacy", None)
                        if self.server.ai_provider_name == "codex_legacy":
                            self.server.ai_provider = None
                            self.server.ai_provider_name = None
                            self.server.ai_models = None
                            self.server.ai_index = None
                        result = {"ok": True}
                except CodexLegacyError as exc:
                    self._json(503, {"error": str(exc)})
                    return
            elif self.path == "/api/chatgpt/connect":
                manager = self.server.chatgpt_manager
                if manager is None:
                    self._json(503, {"error": self.server.chatgpt_error or "Armazenamento seguro indisponível."})
                    return
                profile_id = body.get("profile_id")
                new_account = body.get("new_account", profile_id is None)
                if ((profile_id is not None and
                     (not isinstance(profile_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", profile_id))) or
                        type(new_account) is not bool):
                    raise ValueError("Seleção de conta inválida.")
                self.server._request_timer.cancel()
                try:
                    result = manager.start_sign_in(profile_id=profile_id, new_account=new_account,
                                                   open_browser=False)
                except (CredentialStoreError, OSError, RuntimeError, ValueError):
                    self._json(503, {"error": "Não foi possível iniciar a conexão ChatGPT local."})
                    return
            elif self.path == "/api/chatgpt/accounts/select":
                manager = self.server.chatgpt_manager
                profile_id = body.get("profile_id")
                if manager is None:
                    raise ValueError(self.server.chatgpt_error or "Integração ChatGPT indisponível.")
                if not isinstance(profile_id, str) or len(profile_id) > 64:
                    raise ValueError("Seleção de conta inválida.")
                accounts = manager.select_account(profile_id)
                self.server.chatgpt_catalog = []
                profile = manager.active_profile()
                catalog_loaded = False
                if isinstance(profile, dict) and manager._plan_allowed(profile):
                    self.server._request_timer.cancel()
                    try:
                        self.server.chatgpt_catalog = manager.list_models()
                        catalog_loaded = True
                    except ChatGPTError:
                        self.server.chatgpt_catalog = []
                if (catalog_loaded and isinstance(profile, dict) and profile.get("selected_model") and not any(
                        item["id"] == profile["selected_model"] for item in self.server.chatgpt_catalog)):
                    manager.clear_selected_model()
                self.server.ai_index = None
                result = {**accounts, "models": list(self.server.chatgpt_catalog)}
            elif self.path == "/api/chatgpt/welcome":
                manager = self.server.chatgpt_manager
                profile_id = body.get("profile_id")
                if manager is None:
                    raise ValueError(self.server.chatgpt_error or "Integração ChatGPT indisponível.")
                if not isinstance(profile_id, str) or len(profile_id) > 64:
                    raise ValueError("Conta inválida.")
                manager.mark_plan_welcome_seen(profile_id)
                result = {"ok": True}
            elif self.path == "/api/chatgpt/models/refresh":
                manager = self.server.chatgpt_manager
                if manager is None:
                    raise ValueError(self.server.chatgpt_error or "Integração ChatGPT indisponível.")
                self.server._request_timer.cancel()
                try:
                    self.server.chatgpt_catalog = manager.list_models()
                    result = {"models": list(self.server.chatgpt_catalog)}
                except ChatGPTError as exc:
                    self.server.chatgpt_catalog = []
                    self._json(502, {"error": self._conversation_error_message(exc)})
                    return
            elif self.path == "/api/chatgpt/models/select":
                manager = self.server.chatgpt_manager
                model = body.get("model")
                if manager is None:
                    raise ValueError(self.server.chatgpt_error or "Integração ChatGPT indisponível.")
                if (not isinstance(model, str) or
                        not any(item["id"] == model for item in self.server.chatgpt_catalog)):
                    raise ValueError("Escolha um modelo da conta conectada e atualize o catálogo.")
                manager.set_selected_model(model)
                manager.set_preferred_generation_provider("chatgpt")
                self.server.save_codex_selection(None)
                self.server.activate_provider("chatgpt")
                self.server.ai_index = None
                result = {"ai_enabled": self.server.ai_ready(), "ai_provider": "chatgpt",
                          "model": model, "embedding_provider": getattr(self.server.ai_embedding_provider,
                                                                          "embedding_model", None)}
            elif self.path == "/api/chatgpt/disconnect":
                manager = self.server.chatgpt_manager
                profile_id = body.get("profile_id")
                if manager is None:
                    raise ValueError(self.server.chatgpt_error or "Integração ChatGPT indisponível.")
                if profile_id is not None and not isinstance(profile_id, str):
                    raise ValueError("Conta inválida.")
                self.server._request_timer.cancel()
                try:
                    confirmed = manager.disconnect(profile_id)
                except (CredentialStoreError, OSError, ValueError, RuntimeError):
                    self._json(503, {"error": "Não foi possível remover localmente a conexão ChatGPT."})
                    return
                self.server.chatgpt_catalog = []
                self.server.ai_index = None
                result = {"ok": True, "revocation_confirmed": confirmed,
                          "accounts": manager.accounts()}
            elif self.path == "/api/chatgpt/test":
                manager = self.server.chatgpt_manager
                if manager is None:
                    raise ValueError(self.server.chatgpt_error or "Integração ChatGPT indisponível.")
                if body.get("consent") is not True:
                    raise ValueError("Confirme o envio do teste antes de continuar.")
                profile = manager.active_profile()
                if (not isinstance(profile, dict) or not manager._plan_allowed(profile) or
                        not isinstance(profile.get("selected_model"), str)):
                    raise ValueError("Autorize o uso do plano e selecione um modelo antes do teste.")
                if self.server.chatgpt_provider is None:
                    self.server.chatgpt_provider = ChatGPTProvider(
                        manager,
                        embedding_provider=lambda: self.server.ai_embedding_provider,
                        timeout=self.server.ai_timeout,
                    )
                    self.server._ai_providers["chatgpt"] = self.server.chatgpt_provider
                self.server._request_timer.cancel()
                try:
                    output = self.server.chatgpt_provider.chat([
                        {"role": "user", "content": "Reply exactly: NEXUS connection OK."}
                    ])
                except ChatGPTError as exc:
                    self._json(502, {"error": self._conversation_error_message(exc)})
                    return
                result = {"ok": True, "response": output[:512],
                          "usage": self.server.chatgpt_provider.last_usage}
            elif self.path == "/api/ai/provider/select":
                name = body.get("provider")
                if not isinstance(name, str) or name not in ("chatgpt", "openrouter", "ollama", "codex_legacy"):
                    raise ValueError("Provider inválido.")
                try:
                    self.server.activate_provider(name)
                except (RuntimeError, ValueError) as exc:
                    raise ValueError(str(exc)) from None
                if self.server.chatgpt_manager is not None and name != "codex_legacy":
                    self.server.chatgpt_manager.set_preferred_generation_provider(name)
                self.server.save_codex_selection(self.server.ai_provider.chat_model if name == "codex_legacy" else None)
                result = {"ai_enabled": self.server.ai_ready(), "ai_provider": name,
                          "ai_models": self.server.ai_models}
            elif self.path == "/api/ai/openrouter/configure":
                api_key = body.get("api_key")
                if not isinstance(api_key, str) or not api_key or len(api_key) > 2048:
                    raise ValueError("Informe uma chave OpenRouter válida.")
                self.server._request_timer.cancel()
                from nexus.ai.openrouter import OpenRouterProvider
                try:
                    provider = OpenRouterProvider(api_key=api_key, timeout=self.server.ai_timeout)
                    chats = self._safe_catalog(provider.list_models())
                    embeddings = self._safe_catalog(provider.list_embedding_models())
                except (RuntimeError, ValueError, TypeError):
                    self._json(502, {"error": "Não foi possível validar a chave ou carregar os catálogos do OpenRouter."})
                    return

                timeout = self.server.ai_timeout

                def factory(chat, embedding):
                    return OpenRouterProvider(api_key=api_key, chat_model=chat,
                                              embedding_model=embedding, timeout=timeout)

                self.server.ai_provider = provider
                self.server.ai_provider_name = "openrouter"
                self.server._ai_providers["openrouter"] = provider
                self.server.ai_factory = factory
                self.server.ai_models = None
                self.server.ai_embedding_provider = None
                self.server.ai_catalog = ({item["id"] for item in chats}, {item["id"] for item in embeddings})
                self.server.ai_index = None
                if self.server.chatgpt_manager is not None:
                    self.server.chatgpt_manager.set_preferred_generation_provider("openrouter")
                self.server.save_codex_selection(None)
                result = {"ai_provider": "openrouter", "api_key_configured": True,
                          "chat_models": chats, "embedding_models": embeddings}
            elif self.path == "/api/ai/models":
                provider = self.server._ai_providers.get("openrouter")
                if provider is None and self.server.ai_provider_name == "openrouter":
                    provider = self.server.ai_provider
                if provider is None:
                    raise ValueError("Catálogo indisponível para este provider.")
                self.server._request_timer.cancel()
                try:
                    chats = self._safe_catalog(provider.list_models())
                    embeddings = self._safe_catalog(provider.list_embedding_models())
                    self.server.ai_catalog = ({item["id"] for item in chats}, {item["id"] for item in embeddings})
                    result = {"chat_models": chats, "embedding_models": embeddings}
                except (RuntimeError, ValueError, TypeError):
                    self.server.ai_catalog = None
                    self._json(502, {"error": "Não foi possível carregar o catálogo do provider."})
                    return
            elif self.path == "/api/ai/models/select":
                catalog = self.server.ai_catalog
                chat, embedding = body.get("chat_model"), body.get("embedding_model")
                openrouter_provider = self.server._ai_providers.get("openrouter")
                if openrouter_provider is None and self.server.ai_provider_name == "openrouter":
                    openrouter_provider = self.server.ai_provider
                if (openrouter_provider is None or self.server.ai_factory is None or
                        catalog is None or not isinstance(chat, str) or not isinstance(embedding, str) or
                        chat not in catalog[0] or embedding not in catalog[1]):
                    raise ValueError("Seleção de modelos inválida; carregue o catálogo.")
                try:
                    provider = self.server.ai_factory(chat, embedding)
                except (RuntimeError, ValueError, TypeError):
                    self._json(502, {"error": "Não foi possível configurar os modelos."})
                    return
                self.server.ai_provider = provider
                self.server.ai_provider_name = "openrouter"
                self.server._ai_providers["openrouter"] = provider
                self.server.ai_models = (chat, embedding)
                self.server.ai_embedding_provider = provider
                self.server.ai_index = None
                if self.server.chatgpt_manager is not None:
                    self.server.chatgpt_manager.set_preferred_generation_provider("openrouter")
                self.server.save_codex_selection(None)
                result = {"ai_enabled": True, "ai_provider": "openrouter", "ai_models": self.server.ai_models}
            elif self.path in ("/api/ai/search", "/api/ai/answer"):
                if not self.server.ai_ready():
                    raise ValueError("IA não configurada no servidor.")
                query, limit, strategy = body.get("query"), body.get("limit", 5), body.get("strategy", "hybrid")
                if (not isinstance(query, str) or not query.strip() or len(query) > 1000 or
                        type(limit) is not int or not 1 <= limit <= 5 or strategy not in ("dense", "hybrid")):
                    raise ValueError("Consulta de IA inválida.")
                # Keep the short deadline for request reading; model work has
                # a separate provider socket timeout, not a total deadline.
                self.server._request_timer.cancel()
                started = perf_counter()
                try:
                    index = self.server.semantic_index()
                    if isinstance(index, LexicalIndex) and strategy == "hybrid":
                        strategy = "lexical"
                    hits = index.search(query, self.server.ai_embedding_provider or self.server.ai_provider, strategy=strategy, limit=limit)
                    graph_paths = ()
                    graph = self.server.knowledge_graph()
                    if graph is not None:
                        from nexus.atlas.light_retrieval import expand_hits
                        hits, graph_paths = expand_hits(hits, graph, self.server.lab._documents, limit=limit,
                                                        references=self.server.lab._reference_index, query=query)
                    names = {doc.parsed.revision_id: doc.name for doc in self.server.lab._documents}
                    result = {"strategy": strategy, "graph_paths": graph_paths, "results": [
                        {"document": names[hit.evidence.document_revision_id], "text": hit.text,
                         "span": asdict(hit.evidence), "score": hit.score,
                         "dense_score": hit.dense_score, "lexical_score": hit.lexical_score} for hit in hits]}
                    if self.path == "/api/ai/answer":
                        class FixedHits:
                            def search(self, *args, **kwargs):
                                return hits
                        answer = answer_question(query, FixedHits(), self.server.ai_provider,
                                                 self.server.ai_provider, strategy=strategy, limit=limit)
                        result["answer"] = asdict(answer)
                    result["latency_ms"] = round((perf_counter() - started) * 1000, 3)
                except ChatGPTError as exc:
                    self._json(502, {"error": self._conversation_error_message(exc)})
                    return
                except (RuntimeError, ValueError, TypeError):
                    self._json(502, {"error": "Falha no processamento de IA; verifique o serviço, modelos e limites."})
                    return
            else:
                self._json(404, {"error": "Não encontrado."})
                return
            self._json(200, result)
        except PermissionError:
            self._json(404, {"error": "Conversa indisponível."})
        except (ValueError, UnicodeError, json.JSONDecodeError) as exc:
            self._json(400, {"error": str(exc)})
        except ChatGPTError as exc:
            self._json(503, {"error": self._conversation_error_message(exc)})
        except (OSError, sqlite3.Error, RuntimeError):
            self._json(503, {"error": "Não foi possível concluir a operação. Verifique as dependências e o provider."})

    def _conversation_turn(self, store: ConversationStore, conversation_id: str, message: object,
                           attachments: object = None) -> dict:
        from nexus.conversation.agent import run_turn
        folder_result = self._folder_turn(store, conversation_id, message, attachments)
        if folder_result is not None:
            return folder_result
        history, fingerprint, stamp, index, names, summary = self._conversation_prepare(store, conversation_id, message, attachments)
        checkpoint = self.server.graph_checkpoint(conversation_id, stamp)
        if checkpoint:
            store.track_checkpoint("local", self.server.project_id, conversation_id, checkpoint["thread_id"])
        try:
            options = {"summary": summary} if summary else {}
            if names:
                result = run_turn(self.server.ai_provider, index, message, history, force_search=True, **checkpoint, **options)
            else:
                result = run_turn(self.server.ai_provider, index, message, history, **checkpoint, **options)
        except RuntimeError as exc:
            if str(exc) == "LangGraph is not installed; install the optional conversation dependencies":
                raise ValueError("LangGraph não instalado; consulte o README para instalar as dependências opcionais.") from None
            raise
        return self._conversation_persist(store, conversation_id, message, fingerprint, stamp, result, names)

    def _folder_turn(self, store: ConversationStore, conversation_id: str, message: object, attachments: object) -> dict | None:
        if not isinstance(message, str) or attachments:
            return None
        from nexus.conversation.folder_commands import execute_folder_command
        from nexus.conversation.agent import AgentResult
        store.get("local", self.server.project_id, conversation_id)
        fingerprint = self.server.corpus_fingerprint()
        stamp = self.server.workspace_versions.current("local", self.server.project_id)
        text = execute_folder_command(message, self.server.corpus_store, self.server.project_id, self.server.lab._documents)
        if text is None:
            return None
        result = AgentResult(text, (), (), (), (), "conversation")
        return self._conversation_persist(store, conversation_id, message, fingerprint, stamp, result, {})

    def _conversation_prepare(self, store: ConversationStore, conversation_id: str, message: object,
                              attachments: object = None, *, cancel: Event | None = None):
        if not isinstance(message, str) or not message.strip() or len(message) > 4000:
            raise ValueError("Mensagem inválida (máximo de 4.000 caracteres).")
        if not self.server.ai_ready():
            raise ValueError("Configure modelos de chat e embeddings no laboratório.")
        conversation = store.get("local", self.server.project_id, conversation_id)
        fingerprint = self.server.corpus_fingerprint()
        stamp = self.server.workspace_versions.current("local", self.server.project_id)
        eligible = []
        for item in conversation["messages"]:
            if item["role"] == "assistant" and (item["metadata"].get("temporary_attachments") or
                    item["metadata"].get("corpus_fingerprint") != fingerprint or
                    not self.server.workspace_versions.is_current("local", self.server.project_id, item["metadata"].get("workspace_version"))):
                continue
            eligible.append(item)
        class LazyIndex:
            graph_paths = ()
            @property
            def strategy(inner):
                return getattr(self.server.semantic_index(), "strategy", "hybrid")
            def search(inner, query, provider, *, strategy="hybrid", limit=5):
                index = self.server.semantic_index()
                embedding = self.server.ai_embedding_provider
                hits = index.search(query, embedding if embedding is not None else provider,
                                    strategy=strategy, limit=limit)
                graph = self.server.knowledge_graph()
                if graph is None:
                    inner.graph_paths = ()
                    return hits
                from nexus.atlas.light_retrieval import expand_hits
                hits, inner.graph_paths = expand_hits(hits, graph, self.server.lab._documents, limit=limit,
                                                     references=self.server.lab._reference_index, query=query)
                return hits
            def candidate_requirements(inner, query, *, limit=5, seed_spans=()):
                from nexus.conversation.tools import find_candidate_requirements
                return find_candidate_requirements(self.server.lab, query, limit=limit, seed_spans=seed_spans)
        if attachments is None:
            attachments = []
        if not isinstance(attachments, list):
            raise ValueError("Anexos inválidos.")
        index, names = LazyIndex(), {}
        if attachments:
            from nexus.conversation.attachments import TemporaryAttachmentIndex
            index = TemporaryAttachmentIndex(index, self.server.ai_provider, attachments,
                                             embedding_provider=self.server.ai_embedding_provider,
                                             lexical=self.server.ai_provider_name in ("chatgpt", "codex_legacy") and self.server.ai_embedding_provider is None)
            names = dict(index.names)
        from nexus.conversation.memory import prepare_memory
        summary, history = prepare_memory(store, self.server.ai_provider, "local", self.server.project_id,
                                          conversation_id, eligible, stamp, cancel=cancel)
        return history, fingerprint, stamp, index, names, summary

    def _conversation_persist(self, store: ConversationStore, conversation_id: str,
                              message: str, fingerprint: str, stamp: dict, result,
                              attachment_names: dict[str, str]) -> dict:
        if (self.server.corpus_fingerprint() != fingerprint or
                not self.server.workspace_versions.is_current("local", self.server.project_id, stamp)):
            raise ValueError("O workspace mudou durante a consulta; tente novamente.")
        data = asdict(result)
        text = result.text or "\n\n".join(claim.text for claim in result.claims)
        if result.gaps:
            text += ("\n\n" if text else "") + "Lacunas: " + "; ".join(result.gaps)
        if not text.strip():
            text = "Não encontrei evidências suficientes para responder."
        data["corpus_fingerprint"] = fingerprint
        data["workspace_version"] = stamp
        data["temporary_attachments"] = bool(attachment_names)
        workspace_names = {doc.parsed.revision_id: doc.name for doc in self.server.lab._documents}
        activity_names = {**workspace_names, **attachment_names}
        data["activities"] = [_activity_with_source_names(activity, activity_names)
                              for activity in data["activities"]]
        for source in data["sources"]:
            revision = source["evidence"]["document_revision_id"]
            if revision in attachment_names:
                source["document"] = attachment_names[revision]
                source["scope"] = "turn"
            else:
                source["scope"] = "workspace"
                if revision in workspace_names:
                    source["document"] = workspace_names[revision]
        user_message, assistant_message = store.append_turn("local", self.server.project_id, conversation_id,
                                                            message, text, metadata=data)
        return {"user_message": user_message, "assistant_message": assistant_message}

    def _conversation_stream(self, store: ConversationStore, conversation_id: str, message: object,
                             attachments: object = None) -> None:
        """Forward real runtime events; verified source claims arrive only at completion."""
        from nexus.conversation.agent import stream_turn
        cancel = Event()
        finished = Event()
        iterator = None
        headers_sent = False
        def watch_disconnect() -> None:
            # The browser's AbortController closes the response socket. Observe
            # EOF independently of model events so cancellation reaches the
            # provider even while the graph is waiting between emitted events.
            while not finished.wait(0.1):
                try:
                    readable, _, _ = select.select([self.connection], [], [], 0.1)
                    if readable and not self.connection.recv(1, socket.MSG_PEEK):
                        cancel.set()
                        return
                except (OSError, ValueError):
                    cancel.set()
                    return
        watcher = Thread(target=watch_disconnect, daemon=True)
        watcher.start()
        def send(event: dict) -> None:
            payload = json.dumps(event, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.wfile.write(b"data: " + payload + b"\n\n")
            self.wfile.flush()
        try:
            folder_result = self._folder_turn(store, conversation_id, message, attachments)
            if folder_result is not None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                headers_sent = True
                send({"type": "completed", **folder_result})
                return
            history, fingerprint, stamp, index, names, summary = self._conversation_prepare(
                store, conversation_id, message, attachments, cancel=cancel)
            if cancel.is_set():
                return
            checkpoint = self.server.graph_checkpoint(conversation_id, stamp)
            if checkpoint:
                store.track_checkpoint("local", self.server.project_id, conversation_id, checkpoint["thread_id"])
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            headers_sent = True
            options = {"summary": summary} if summary else {}
            if names:
                iterator = stream_turn(self.server.ai_provider, index, message, history, cancel, force_search=True, **checkpoint, **options)
            else:
                iterator = stream_turn(self.server.ai_provider, index, message, history, cancel, **checkpoint, **options)
            for event in iterator:
                if cancel.is_set():
                    break
                if event.get("type") == "completed":
                    saved = self._conversation_persist(store, conversation_id, message, fingerprint, stamp, event["result"], names)
                    send({"type": "completed", **saved})
                else:
                    if event.get("type") == "activity_completed":
                        if (self.server.corpus_fingerprint() != fingerprint or
                                not self.server.workspace_versions.is_current("local", self.server.project_id, stamp)):
                            raise ValueError("O workspace mudou durante a consulta; tente novamente.")
                        current_names = {doc.parsed.revision_id: doc.name for doc in self.server.lab._documents}
                        event = _activity_with_source_names(event, {**current_names, **names})
                    send(event)
        except (ConnectionError, OSError):
            if not headers_sent and not cancel.is_set():
                raise
            cancel.set()
        except Exception as exc:
            if cancel.is_set():
                return
            if not headers_sent:
                raise
            cancel.set()
            error = self._conversation_error_message(exc)
            try:
                send({"type": "error", "message": error})
            except (ConnectionError, OSError):
                pass
        finally:
            finished.set()
            cancel.set()
            close = getattr(iterator, "close", None)
            if callable(close):
                close()
            watcher.join(timeout=0.5)
            self.close_connection = True


def main() -> None:
    parser = argparse.ArgumentParser(description="NEXUS Studio experimental local")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--conversation-db", default=str(Path.cwd() / ".nexus-data" / "conversations.sqlite3"),
                        help="Banco local não criptografado para conversas não sensíveis")
    parser.add_argument("--provider", choices=("ollama", "openrouter"), help="Provider inicial do Studio")
    parser.add_argument("--chat-model", help="Identificador do modelo de chat")
    parser.add_argument("--embedding-model", help="Identificador do modelo de embeddings")
    parser.add_argument("--ai-timeout", type=float, default=60.0, help="Timeout por operação de socket")
    parser.add_argument("--ollama-chat-model", help="Ativa IA com Ollama no servidor local; informe ambos modelos")
    parser.add_argument("--ollama-embedding-model", help="Modelo local de embeddings")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434", help="Origem Ollama em loopback")
    parser.add_argument("--ollama-timeout", type=float, default=60.0, help="Timeout de socket por operação, segundos")
    args = parser.parse_args()
    legacy = bool(args.ollama_chat_model or args.ollama_embedding_model)
    generic = bool(args.chat_model or args.embedding_model)
    if legacy and (generic or args.provider == "openrouter"):
        parser.error("não misture opções de modelos Ollama legadas com as opções genéricas")
    selected = args.provider or ("ollama" if legacy else None)
    if not selected and generic:
        parser.error("informe --provider para selecionar os modelos")
    chat_model = args.ollama_chat_model if legacy else args.chat_model
    embedding_model = args.ollama_embedding_model if legacy else args.embedding_model
    if selected == "ollama" and not (chat_model and embedding_model):
        parser.error("informe ambos os modelos de chat e embeddings")
    if selected == "openrouter" and bool(chat_model) != bool(embedding_model):
        parser.error("informe ambos os modelos, ou selecione ambos no Studio")
    factory = None
    try:
        if selected == "ollama":
            provider = OllamaProvider(args.ollama_url, chat_model=chat_model, embedding_model=embedding_model,
                                      timeout=args.ollama_timeout if legacy else args.ai_timeout)
        elif selected == "openrouter":
            from nexus.ai.openrouter import OpenRouterProvider
            key = os.environ.get("OPENROUTER_API_KEY", "")
            if key.strip():
                def factory(chat, embedding):
                    return OpenRouterProvider(api_key=key, chat_model=chat,
                                              embedding_model=embedding, timeout=args.ai_timeout)
                provider = factory(chat_model, embedding_model)
            elif chat_model or embedding_model:
                parser.error("sem OPENROUTER_API_KEY, inicie sem modelos e configure a chave pelo Studio")
            else:
                provider = None
        else:
            provider = None
    except (ValueError, RuntimeError):
        parser.error("configuração de provider inválida")
    models = (chat_model, embedding_model) if provider is not None and chat_model and embedding_model else None
    conversation_path = Path(args.conversation_db)
    checkpoint_path = str(conversation_path.with_name(conversation_path.stem + "-checkpoints.sqlite3"))
    server = StudioServer(args.port, ai_provider=provider, ai_provider_name=selected,
                          ai_factory=factory, ai_models=models, ai_timeout=args.ai_timeout,
                          conversation_db=args.conversation_db,
                          checkpoint_db=checkpoint_path, knowledge_linking=True)
    print(f"NEXUS Studio: http://127.0.0.1:{server.server_port}/ (Ctrl+C para parar)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
