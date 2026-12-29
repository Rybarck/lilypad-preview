"""Bounded Ollama HTTP adapter for a trusted, local-only host.

Inputs are supplied explicitly by the caller; this module does not implement
authorization, prevent prompt injection, or publish protected data. A local
server can itself proxy models elsewhere: deployment must verify its settings.
No HTTP error response bodies or submitted text are included in exceptions.
"""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from collections.abc import Iterator
from threading import Event
from urllib.parse import urlsplit

MAX_REQUEST_BYTES = 2_000_000
MAX_RESPONSE_BYTES = 8_000_000
MAX_BATCH = 128
MAX_DIMENSIONS = 16_384


class OllamaError(RuntimeError):
    """The local service failed or returned an invalid response."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _model(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError("invalid model")
    return value


class OllamaProvider:
    """Call Ollama's chat and embedding endpoints over loopback.

    The timeout bounds individual socket operations, not a total deadline.
    Separate model names permit task-specific models. Structured output requests
    constrain the provider; callers must independently validate returned JSON.
    """

    def __init__(self, base_url: str = "http://127.0.0.1:11434", *,
                 chat_model: str, embedding_model: str, timeout: float = 60.0) -> None:
        if not isinstance(base_url, str):
            raise ValueError("invalid Ollama URL")
        try:
            parts = urlsplit(base_url)
            port = parts.port
        except ValueError as exc:
            raise ValueError("invalid Ollama URL") from exc
        if (parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost", "::1") or
                parts.username is not None or parts.password is not None or parts.path not in ("", "/") or
                parts.query or parts.fragment or port == 0):
            raise ValueError("Ollama URL must be a loopback HTTP origin")
        host = "[::1]" if parts.hostname == "::1" else "127.0.0.1"
        self._base_url = f"http://{host}:{port or 11434}"
        self.chat_model = _model(chat_model)
        self.embedding_model = _model(embedding_model)
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or
                not 0 < timeout <= 600 or not math.isfinite(timeout)):
            raise ValueError("invalid timeout")
        self.timeout = float(timeout)
        # No environment-configured proxy or redirect may send inputs elsewhere.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def _post(self, path: str, payload: dict) -> dict:
        try:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
            raise ValueError("invalid request") from exc
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError("request exceeds size limit")
        request = urllib.request.Request(self._base_url + path, data=body,
                                         headers={"Content-Type": "application/json"}, method="POST")
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise OllamaError("Ollama response exceeds size limit")
            result = json.loads(raw.decode("utf-8"))
        except OllamaError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError, ValueError, RecursionError) as exc:
            raise OllamaError("Ollama request failed or returned invalid JSON") from None
        if not isinstance(result, dict):
            raise OllamaError("Ollama returned an invalid response")
        return result

    def embed(self, texts: list[str]) -> list[list[float]]:
        if (not isinstance(texts, list) or not 1 <= len(texts) <= MAX_BATCH or
                any(not isinstance(text, str) or not text.strip() for text in texts)):
            raise ValueError("texts must be a nonempty bounded list of nonempty strings")
        result = self._post("/api/embed", {"model": self.embedding_model, "input": texts, "truncate": False})
        vectors = result.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise OllamaError("Ollama returned invalid embeddings")
        dimension = None
        cleaned: list[list[float]] = []
        for vector in vectors:
            if not isinstance(vector, list) or not 1 <= len(vector) <= MAX_DIMENSIONS:
                raise OllamaError("Ollama returned invalid embeddings")
            if dimension is None:
                dimension = len(vector)
            try:
                valid = all(type(v) in (int, float) and math.isfinite(v) for v in vector)
            except OverflowError:
                valid = False
            if len(vector) != dimension or not valid:
                raise OllamaError("Ollama returned invalid embeddings")
            cleaned.append([float(v) for v in vector])
        return cleaned

    def chat(self, messages: list[dict[str, str]], *, json_schema: dict | None = None) -> str:
        if (not isinstance(messages, list) or not 1 <= len(messages) <= 100 or
                any(not isinstance(m, dict) or set(m) != {"role", "content"} or
                    m["role"] not in ("system", "user", "assistant") or
                    not isinstance(m["content"], str) or not m["content"].strip() for m in messages)):
            raise ValueError("invalid chat messages")
        if json_schema is not None and not isinstance(json_schema, dict):
            raise ValueError("json_schema must be a dictionary")
        payload = {"model": self.chat_model, "messages": messages, "stream": False,
                   "options": {"num_predict": 512}}
        if json_schema is not None:
            payload["format"] = json_schema
        result = self._post("/api/chat", payload)
        message = result.get("message")
        if (result.get("done") is not True or result.get("done_reason") == "length" or not isinstance(message, dict) or
                not isinstance(message.get("content"), str) or not message["content"].strip()):
            raise OllamaError("Ollama returned invalid chat response")
        return message["content"]

    def stream_chat(self, messages: list[dict[str, str]], *, cancel: Event | None = None) -> Iterator[str]:
        """Yield actual Ollama NDJSON text deltas, closing the response on exit.

        Cancellation is checked before opening and between reads; an outstanding
        socket read can take up to the per-operation timeout. The model output
        is unvalidated; do not use this method to publish grounded claims.
        """
        if (not isinstance(messages, list) or not 1 <= len(messages) <= 100 or
                any(not isinstance(m, dict) or set(m) != {"role", "content"} or
                    m["role"] not in ("system", "user", "assistant") or
                    not isinstance(m["content"], str) or not m["content"].strip() for m in messages)):
            raise ValueError("invalid chat messages")
        if cancel is not None and not isinstance(cancel, Event):
            raise ValueError("invalid cancellation event")
        if cancel is not None and cancel.is_set():
            return
        try:
            body = json.dumps({"model": self.chat_model, "messages": messages, "stream": True,
                               "options": {"num_predict": 512}}, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, UnicodeError, RecursionError):
            raise ValueError("invalid request") from None
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError("request exceeds size limit")
        request = urllib.request.Request(self._base_url + "/api/chat", data=body,
                                         headers={"Content-Type": "application/json", "Accept": "application/x-ndjson"}, method="POST")
        total = 0
        complete = False
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                while True:
                    if cancel is not None and cancel.is_set():
                        return
                    line = response.readline(1_000_001)
                    if cancel is not None and cancel.is_set():
                        return
                    total += len(line)
                    if len(line) > 1_000_000 or total > MAX_RESPONSE_BYTES:
                        raise OllamaError("Ollama stream exceeds size limit")
                    if not line:
                        break
                    event = json.loads(line.decode("utf-8"))
                    if not isinstance(event, dict) or "error" in event or type(event.get("done")) is not bool:
                        raise OllamaError("invalid Ollama stream")
                    if event["done"] and event.get("done_reason") not in (None, "stop"):
                        raise OllamaError("incomplete Ollama stream")
                    message = event.get("message")
                    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
                        raise OllamaError("invalid Ollama stream")
                    if message["content"]:
                        yield message["content"]
                    if event["done"]:
                        complete = True
                        break
            if not complete:
                raise OllamaError("incomplete Ollama stream")
        except OllamaError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError, ValueError, RecursionError):
            raise OllamaError("Ollama stream failed") from None
