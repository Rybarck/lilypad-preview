"""Bounded OpenRouter adapter; provider inputs leave the local machine.

Only an explicitly authorized, non-sensitive corpus may be sent. This class
does not implement ACL, tenant isolation, budget accounting or disclosure.
Provider error bodies and credentials are deliberately never exposed.
"""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from collections.abc import Iterator
from threading import Event

_ORIGIN = "https://openrouter.ai/api/v1"
MAX_REQUEST_BYTES = 2_000_000
MAX_RESPONSE_BYTES = 8_000_000
MAX_BATCH = 128
MAX_DIMENSIONS = 16_384
MAX_MODELS = 10_000


class OpenRouterError(RuntimeError):
    """OpenRouter could not complete a request or returned an invalid response."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _model(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError("invalid model")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeError:
        raise ValueError("invalid model") from None
    return value


class OpenRouterProvider:
    """Fixed HTTPS endpoint; chat and embedding models are configured separately.

    `timeout` bounds each socket operation, not total request duration. Calls
    can incur external cost; provider authorization and cost limits are the
    host's responsibility. Schema enforcement depends on model compatibility.
    """

    def __init__(self, *, api_key: str, chat_model: str | None = None, embedding_model: str | None = None,
                 timeout: float = 60.0) -> None:
        if (not isinstance(api_key, str) or not api_key or len(api_key) > 2048 or
                any(not 33 <= ord(char) <= 126 for char in api_key)):
            raise ValueError("invalid API key")
        self._api_key = api_key
        self.chat_model = _model(chat_model) if chat_model is not None else None
        self.embedding_model = _model(embedding_model) if embedding_model is not None else None
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or
                not 0 < timeout <= 600 or not math.isfinite(timeout)):
            raise ValueError("invalid timeout")
        self.timeout = float(timeout)
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def with_models(self, *, chat_model: str, embedding_model: str) -> OpenRouterProvider:
        """Create a new configured instance while keeping the key in backend memory."""
        return OpenRouterProvider(api_key=self._api_key, chat_model=chat_model,
                                  embedding_model=embedding_model, timeout=self.timeout)

    def _request(self, path: str, payload: dict | None = None) -> dict:
        if path not in ("/chat/completions", "/embeddings", "/models", "/embeddings/models"):
            raise ValueError("invalid endpoint")
        body = None
        if payload is not None:
            try:
                body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            except (TypeError, ValueError, UnicodeError, RecursionError):
                raise ValueError("invalid request") from None
            if len(body) > MAX_REQUEST_BYTES:
                raise ValueError("request exceeds size limit")
        request = urllib.request.Request(_ORIGIN + path, data=body,
                                         headers={"Authorization": "Bearer " + self._api_key,
                                                  "Content-Type": "application/json"},
                                         method="POST" if payload is not None else "GET")
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise OpenRouterError("OpenRouter response exceeds size limit")
            result = json.loads(raw.decode("utf-8"))
        except OpenRouterError:
            raise
        except urllib.error.HTTPError as exc:
            # Retain only the numeric status for safe diagnostics. Never read
            # or expose the provider body, which may contain user content.
            raise OpenRouterError("OpenRouter returned an HTTP error", status_code=exc.code) from None
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError, ValueError, RecursionError):
            raise OpenRouterError("OpenRouter request failed or returned invalid JSON") from None
        if not isinstance(result, dict):
            raise OpenRouterError("OpenRouter returned an invalid response")
        return result

    def _models(self, path: str) -> list[dict[str, str]]:
        data = self._request(path).get("data")
        if not isinstance(data, list) or len(data) > MAX_MODELS:
            raise OpenRouterError("OpenRouter returned an invalid model catalog")
        result = []
        seen: set[str] = set()
        for item in data:
            if not isinstance(item, dict):
                raise OpenRouterError("OpenRouter returned an invalid model catalog")
            model_id, name = item.get("id"), item.get("name")
            if (not isinstance(model_id, str) or not model_id.strip() or len(model_id) > 256 or
                    not isinstance(name, str) or not name.strip() or len(name) > 512 or model_id in seen):
                raise OpenRouterError("OpenRouter returned an invalid model catalog")
            seen.add(model_id)
            result.append({"id": model_id, "name": name})
        return result

    def list_models(self) -> list[dict[str, str]]:
        """Fetch the bounded chat model catalog; availability is not guaranteed."""
        return self._models("/models")

    def list_embedding_models(self) -> list[dict[str, str]]:
        """Fetch the bounded embedding model catalog."""
        return self._models("/embeddings/models")

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.embedding_model is None:
            raise ValueError("embedding model is not configured")
        if (not isinstance(texts, list) or not 1 <= len(texts) <= MAX_BATCH or
                any(not isinstance(text, str) or not text.strip() for text in texts)):
            raise ValueError("texts must be a nonempty bounded list of nonempty strings")
        data = self._request("/embeddings", {"model": self.embedding_model, "input": texts,
                                             "encoding_format": "float"}).get("data")
        if not isinstance(data, list) or len(data) != len(texts):
            raise OpenRouterError("OpenRouter returned invalid embeddings")
        ordered: list[list[float] | None] = [None] * len(texts)
        dimension = None
        for item in data:
            if not isinstance(item, dict):
                raise OpenRouterError("OpenRouter returned invalid embeddings")
            index, vector = item.get("index"), item.get("embedding")
            if (type(index) is not int or not 0 <= index < len(texts) or ordered[index] is not None or
                    not isinstance(vector, list) or not 1 <= len(vector) <= MAX_DIMENSIONS):
                raise OpenRouterError("OpenRouter returned invalid embeddings")
            if dimension is None:
                dimension = len(vector)
            try:
                valid = all(type(v) in (int, float) and math.isfinite(v) for v in vector)
            except OverflowError:
                valid = False
            if len(vector) != dimension or not valid:
                raise OpenRouterError("OpenRouter returned invalid embeddings")
            ordered[index] = [float(v) for v in vector]
        return [vector for vector in ordered if vector is not None]

    def chat(self, messages: list[dict[str, str]], *, json_schema: dict | None = None) -> str:
        if self.chat_model is None:
            raise ValueError("chat model is not configured")
        if (not isinstance(messages, list) or not 1 <= len(messages) <= 100 or
                any(not isinstance(m, dict) or set(m) != {"role", "content"} or
                    m["role"] not in ("system", "user", "assistant") or
                    not isinstance(m["content"], str) or not m["content"].strip() for m in messages)):
            raise ValueError("invalid chat messages")
        if json_schema is not None and not isinstance(json_schema, dict):
            raise ValueError("json_schema must be a dictionary")
        payload = {"model": self.chat_model, "messages": messages, "stream": False,
                   "max_tokens": 1024}
        if json_schema is not None:
            payload["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "nexus_output", "strict": True, "schema": json_schema}}
            payload["provider"] = {"require_parameters": True}
        result = self._request("/chat/completions", payload)
        choices = result.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise OpenRouterError("OpenRouter returned an invalid chat response")
        choice = choices[0]
        message = choice.get("message")
        if (choice.get("finish_reason") != "stop" or not isinstance(message, dict) or
                not isinstance(message.get("content"), str) or not message["content"].strip()):
            raise OpenRouterError("OpenRouter returned an invalid or incomplete chat response")
        return message["content"]

    def stream_chat(self, messages: list[dict[str, str]], *, cancel: Event | None = None) -> Iterator[str]:
        """Yield actual OpenRouter text deltas; never invent or replay chunks.

        Cancellation is checked between network reads; an outstanding read may
        take up to the socket timeout. Unvalidated output must not be published
        as evidence-grounded or used with protected data.
        """
        if self.chat_model is None:
            raise ValueError("chat model is not configured")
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
                               "max_tokens": 1024}, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, UnicodeError, RecursionError):
            raise ValueError("invalid request") from None
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError("request exceeds size limit")
        request = urllib.request.Request(_ORIGIN + "/chat/completions", data=body,
                                         headers={"Authorization": "Bearer " + self._api_key,
                                                  "Content-Type": "application/json",
                                                  "Accept": "text/event-stream"}, method="POST")
        total = 0
        completed = False
        stopped = False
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
                        raise OpenRouterError("OpenRouter stream exceeds size limit")
                    if not line:
                        break
                    if line.startswith(b":") or not line.strip():
                        continue
                    if not line.startswith(b"data:"):
                        raise OpenRouterError("invalid OpenRouter stream")
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        completed = True
                        break
                    event = json.loads(data.decode("utf-8"))
                    if not isinstance(event, dict) or "error" in event:
                        raise OpenRouterError("OpenRouter stream failed")
                    choices = event.get("choices")
                    if not isinstance(choices, list):
                        raise OpenRouterError("invalid OpenRouter stream")
                    for choice in choices:
                        if not isinstance(choice, dict) or choice.get("finish_reason") not in (None, "stop"):
                            raise OpenRouterError("incomplete OpenRouter stream")
                        if choice.get("finish_reason") == "stop":
                            stopped = True
                        delta = choice.get("delta", {})
                        if not isinstance(delta, dict):
                            raise OpenRouterError("invalid OpenRouter stream")
                        text = delta.get("content")
                        if text is not None:
                            if not isinstance(text, str):
                                raise OpenRouterError("invalid OpenRouter stream")
                            if text:
                                yield text
            if not completed or not stopped:
                raise OpenRouterError("incomplete OpenRouter stream")
        except OpenRouterError:
            raise
        except urllib.error.HTTPError as exc:
            raise OpenRouterError("OpenRouter stream returned an HTTP error", status_code=exc.code) from None
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError, ValueError, RecursionError):
            raise OpenRouterError("OpenRouter stream failed") from None
