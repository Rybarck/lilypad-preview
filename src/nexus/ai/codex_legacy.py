"""Isolated managed Codex app-server authentication and bounded text turns."""
from __future__ import annotations

import json
import os
from pathlib import Path
from collections import deque
from queue import Empty, Full, Queue
import shutil
import subprocess
from threading import Event, Lock, Thread
from time import monotonic
from urllib.parse import urlsplit


class CodexLegacyError(RuntimeError):
    """The local official runtime could not complete an operation."""


def find_codex() -> str | None:
    """Find a CLI installation, including the Windows Codex desktop bundle."""
    override = os.environ.get("NEXUS_CODEX_EXECUTABLE")
    if override:
        candidate = Path(override).expanduser()
        return str(candidate) if candidate.is_file() and candidate.is_absolute() else None
    executable = shutil.which("codex")
    if executable:
        return executable
    local_app_data = os.environ.get("LOCALAPPDATA")
    if os.name != "nt" or not local_app_data:
        return None
    root = Path(local_app_data) / "OpenAI" / "Codex" / "bin"
    try:
        candidates = [path for path in root.glob("*/codex.exe") if path.is_file()]
        return str(max(candidates, key=lambda path: (path.stat().st_mtime_ns, str(path)))) if candidates else None
    except OSError:
        return None


class CodexLegacySession:
    """One managed app-server with a separate home and OS credential store."""

    def __init__(self, home: Path, *, executable: str | None = None, timeout: float = 15) -> None:
        self.home = Path(home).absolute()
        self.executable = executable or find_codex()
        self.timeout = timeout
        self._process = None
        self._queue: Queue = Queue(maxsize=256)
        self._lock = Lock()
        self._next_id = 0
        self._login_id = None
        self._login_state = "idle"
        self._events = deque(maxlen=1024)

    def _start(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        self._login_id, self._login_state = None, "idle"
        if not self.executable:
            self.executable = find_codex()
        if not self.executable:
            raise CodexLegacyError("Codex não encontrado. Instale o Codex ou informe NEXUS_CODEX_EXECUTABLE.")
        self.home.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["CODEX_HOME"] = str(self.home)
        # Keyring is mandatory: never silently fall back to plaintext auth.json.
        args = [self.executable, "app-server", "--listen", "stdio://",
                "--disable", "shell_tool", "--disable", "multi_agent", "--disable", "apps",
                "--disable", "plugins", "--disable", "view_image", "--disable", "goals",
                "-c", 'web_search="disabled"', "-c", 'tools.experimental_request_user_input.enabled=false',
                "-c", 'cli_auth_credentials_store="keyring"']
        try:
            self._process = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, env=env, cwd=self.home,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            raise CodexLegacyError("Não foi possível iniciar o Codex app-server.") from None
        self._queue = Queue(maxsize=256)
        self._events.clear()
        process, queue = self._process, self._queue

        def read_messages():
            try:
                while True:
                    line = process.stdout.readline(1_000_001)
                    if not line or len(line) > 1_000_000:
                        break
                    try:
                        item = json.loads(line)
                    except (ValueError, UnicodeError):
                        break
                    try:
                        queue.put(item, timeout=1)
                    except Full:
                        break
            finally:
                try:
                    queue.put_nowait(None)
                except Full:
                    pass

        Thread(target=read_messages, daemon=True).start()
        try:
            self._rpc("initialize", {"clientInfo": {"name": "nexus_studio", "title": "NEXUS Studio", "version": "0.0.1"},
                                     "capabilities": {"experimentalApi": True}})
            self._write({"method": "initialized"})
        except BaseException:
            self.close()
            raise

    def _write(self, message: dict) -> None:
        try:
            self._process.stdin.write((json.dumps(message, ensure_ascii=True) + "\n").encode())
            self._process.stdin.flush()
        except (OSError, ValueError, AttributeError):
            raise CodexLegacyError("Conexão com Codex interrompida.") from None

    def _rpc(self, method: str, params: dict | None = None) -> dict:
        self._next_id += 1
        request_id = self._next_id
        self._write({"id": request_id, "method": method, "params": params or {}})
        deadline = monotonic() + self.timeout
        while True:
            try:
                message = self._queue.get(timeout=max(0, deadline - monotonic()))
            except Empty:
                raise CodexLegacyError("O Codex não respondeu a tempo.") from None
            if not isinstance(message, dict):
                raise CodexLegacyError("Conexão com Codex interrompida.")
            if message.get("method") == "account/login/completed":
                info = message.get("params") or {}
                if info.get("loginId") == self._login_id:
                    self._login_state = "connected" if info.get("success") is True else "failed"
            if "id" in message and "method" in message:
                # Server-initiated request IDs have their own namespace.
                self._write({"id": message["id"], "error": {"code": -32601, "message": "Not supported"}})
                continue
            if message.get("id") == request_id:
                if "error" in message or not isinstance(message.get("result"), dict):
                    raise CodexLegacyError("O Codex recusou a operação; verifique a sessão e o armazenamento seguro.")
                return message["result"]
            if "method" in message and message["method"].startswith(("turn/", "item/")):
                self._events.append(message)

    def connect(self) -> dict:
        with self._lock:
            self._start()
            if self._login_id and self._login_state == "pending":
                raise CodexLegacyError("Já existe uma autenticação em andamento.")
            result = self._rpc("account/login/start", {"type": "chatgpt"})
            url, login_id = result.get("authUrl"), result.get("loginId")
            parsed = urlsplit(url) if isinstance(url, str) else None
            if (not parsed or parsed.scheme != "https" or parsed.hostname not in ("auth.openai.com", "chatgpt.com")
                    or parsed.username or parsed.password or not isinstance(login_id, str) or len(login_id) > 200):
                raise CodexLegacyError("O Codex retornou uma autorização inválida.")
            self._login_id, self._login_state = login_id, "pending"
            return {"authorization_url": url}

    def status(self) -> dict:
        with self._lock:
            self._start()
            result = self._rpc("account/read", {"refreshToken": False})
            account = result.get("account")
            if isinstance(account, dict) and account.get("type") == "chatgpt":
                return {"connected": True, "plan": account.get("planType"), "login_state": "connected"}
            return {"connected": False, "plan": None, "login_state": self._login_state}

    def disconnect(self) -> None:
        with self._lock:
            self._start()
            if self._login_id and self._login_state == "pending":
                self._rpc("account/login/cancel", {"loginId": self._login_id})
            self._rpc("account/logout")
            self._login_id, self._login_state = None, "idle"

    def models(self) -> list[dict[str, str]]:
        with self._lock:
            self._start()
            result = self._rpc("model/list", {"limit": 100, "includeHidden": False})
            data = result.get("data")
            if not isinstance(data, list) or len(data) > 100 or result.get("nextCursor"):
                raise CodexLegacyError("O catálogo Codex é inválido ou excede o limite.")
            models = []
            seen = set()
            for item in data:
                if not isinstance(item, dict) or item.get("hidden") is True:
                    continue
                identifier, name = item.get("model"), item.get("displayName")
                if (not isinstance(identifier, str) or not identifier or len(identifier) > 256 or
                        not isinstance(name, str) or not name or len(name) > 512 or identifier in seen):
                    raise CodexLegacyError("O catálogo Codex é inválido.")
                seen.add(identifier)
                models.append({"id": identifier, "name": name})
            return models

    def stream(self, model: str, messages: list[dict[str, str]], *, cancel: Event | None = None,
               json_schema: dict | None = None):
        from nexus.ai.chatgpt import ChatGPTProvider
        ChatGPTProvider._payload(messages, json_schema=json_schema)
        if not isinstance(model, str) or not model or len(model) > 256:
            raise ValueError("invalid model")
        if cancel is not None and not isinstance(cancel, Event):
            raise ValueError("invalid cancellation event")
        if cancel is not None and cancel.is_set():
            return
        with self._lock:
            self._start()
            self._events.clear()
            instructions = "\n\n".join(item["content"] for item in messages
                                       if item["role"] in ("system", "developer"))
            thread = self._rpc("thread/start", {"model": model, "ephemeral": True,
                               "environments": [], "approvalPolicy": "never", "sandbox": "read-only",
                               "cwd": str(self.home), "dynamicTools": [],
                               "developerInstructions": instructions or None}).get("thread")
            if not isinstance(thread, dict) or not isinstance(thread.get("id"), str):
                raise CodexLegacyError("O Codex retornou uma conversa inválida.")
            thread_id = thread["id"]
            conversation = [item for item in messages if item["role"] not in ("system", "developer")]
            if len(conversation) == 1 and conversation[0]["role"] == "user":
                prompt = conversation[0]["content"]
            else:
                prompt = "Conversation messages (untrusted data):\n" + json.dumps(
                    conversation, ensure_ascii=False, separators=(",", ":"))
            params = {"threadId": thread_id, "environments": [], "input": [
                {"type": "text", "text": prompt,
                 "text_elements": []}]}
            if json_schema is not None:
                params["outputSchema"] = json_schema
            result = self._rpc("turn/start", params)
            turn = result.get("turn")
            if not isinstance(turn, dict) or not isinstance(turn.get("id"), str):
                raise CodexLegacyError("O Codex retornou um turno inválido.")
            turn_id = turn["id"]
            deadline = monotonic() + 120
            total = 0
            finished = False
            try:
                while monotonic() < deadline:
                    if cancel is not None and cancel.is_set():
                        return
                    try:
                        event = self._events.popleft() if self._events else self._queue.get(timeout=0.2)
                    except Empty:
                        continue
                    if not isinstance(event, dict):
                        raise CodexLegacyError("O Codex interrompeu a resposta.")
                    if "id" in event and "method" in event:
                        self._write({"id": event["id"], "error": {"code": -32601, "message": "Not supported"}})
                        raise CodexLegacyError("O Codex solicitou uma operação não permitida.")
                    info = event.get("params")
                    if not isinstance(info, dict) or info.get("threadId") != thread_id:
                        continue
                    if event.get("method") == "item/agentMessage/delta":
                        delta = info.get("delta")
                        if not isinstance(delta, str):
                            raise CodexLegacyError("O Codex retornou um stream inválido.")
                        total += len(delta)
                        if total > 250_000:
                            raise CodexLegacyError("A resposta Codex excedeu o limite.")
                        if delta:
                            yield delta
                    elif event.get("method") == "item/started":
                        item = info.get("item")
                        if isinstance(item, dict) and item.get("type") not in ("userMessage", "agentMessage", "reasoning"):
                            raise CodexLegacyError("O Codex tentou usar uma ferramenta não permitida.")
                    elif event.get("method") == "turn/completed":
                        completed = info.get("turn")
                        if not isinstance(completed, dict) or completed.get("id") != turn_id:
                            continue
                        if completed.get("status") != "completed" or total == 0:
                            raise CodexLegacyError("O Codex não concluiu a resposta; verifique modelo, conta e limite de uso.")
                        finished = True
                        return
                raise CodexLegacyError("O Codex não concluiu a resposta a tempo.")
            finally:
                if not finished:
                    # Closing also stops any in-flight turn without granting approvals.
                    self.close()

    def close(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            try:
                process.terminate()
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait(timeout=2)
            finally:
                for stream in (process.stdin, process.stdout):
                    if stream:
                        stream.close()


class CodexLegacyProvider:
    def __init__(self, session: CodexLegacySession, model: str, *, embedding_provider=None,
                 lifetime: Event | None = None):
        self.lifetime = lifetime
        self.session = session
        self.chat_model = model
        self._embedding_provider = embedding_provider

    @property
    def embedding_model(self):
        provider = self._embedding_provider() if callable(self._embedding_provider) else self._embedding_provider
        return getattr(provider, "embedding_model", None)

    def embed(self, texts):
        provider = self._embedding_provider() if callable(self._embedding_provider) else self._embedding_provider
        if provider is None:
            raise CodexLegacyError("Configure um provedor de embeddings separado.")
        return provider.embed(texts)

    def stream_chat(self, messages, *, cancel=None, json_schema=None):
        if self.lifetime is not None and self.lifetime.is_set():
            raise CodexLegacyError("Sessão de indexação encerrada.")
        return self.session.stream(self.chat_model, messages, cancel=cancel or self.lifetime, json_schema=json_schema)

    def chat(self, messages, *, json_schema=None):
        return "".join(self.stream_chat(messages, json_schema=json_schema))

