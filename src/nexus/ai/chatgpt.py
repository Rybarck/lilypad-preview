"""Responses API provider for an authorized ChatGPT plan session."""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.request
from collections.abc import Iterator
from threading import Event, RLock
from typing import Callable

from nexus.ai.chatgpt_oauth import API_ORIGIN, ChatGPTAuthManager, ChatGPTError

MAX_REQUEST_BYTES = 2_000_000
MAX_RESPONSE_BYTES = 8_000_000
MAX_SSE_LINE_BYTES = 1_000_000
MAX_INPUT_CHARS = 250_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ChatGPTProvider:
    """Chat provider using SIWC credentials and account-specific model slugs.

    Embeddings are intentionally delegated to a separately configured provider;
    subscription-based ChatGPT plan usage does not expose an embedding endpoint.
    """

    def __init__(self, auth: ChatGPTAuthManager, *, embedding_provider=None,
                 timeout: float = 60.0) -> None:
        if not callable(getattr(auth, "access_token", None)):
            raise ValueError("ChatGPT authentication manager is required")
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or
                not math.isfinite(timeout) or not 0 < timeout <= 600):
            raise ValueError("invalid timeout")
        self.auth = auth
        self._embedding_provider = embedding_provider
        self.timeout = float(timeout)
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        self._usage_lock = RLock()
        self._last_usage: dict[str, int] | None = None

    @property
    def chat_model(self) -> str | None:
        profile = self.auth.active_profile()
        value = profile.get("selected_model") if isinstance(profile, dict) else None
        return value if isinstance(value, str) and value else None

    @property
    def embedding_model(self) -> str | None:
        provider = self._embedding_provider() if callable(self._embedding_provider) else self._embedding_provider
        value = getattr(provider, "embedding_model", None) if provider is not None else None
        return value if isinstance(value, str) and value else None

    @property
    def last_usage(self) -> dict[str, int] | None:
        with self._usage_lock:
            return dict(self._last_usage) if self._last_usage is not None else None

    def embed(self, texts: list[str]) -> list[list[float]]:
        provider = self._embedding_provider() if callable(self._embedding_provider) else self._embedding_provider
        if provider is None or not callable(getattr(provider, "embed", None)):
            raise ChatGPTError("Configure a separate embedding provider to use vector search.",
                               code="embedding_provider_required")
        return provider.embed(texts)

    def chat(self, messages: list[dict[str, str]], *, json_schema: dict | None = None) -> str:
        parts = list(self.stream_chat(messages, json_schema=json_schema))
        result = "".join(parts)
        if not result.strip():
            raise ChatGPTError("ChatGPT completed without a text response.", code="empty_response")
        return result

    def stream_chat(self, messages: list[dict[str, str]], *, cancel: Event | None = None,
                    json_schema: dict | None = None) -> Iterator[str]:
        """Yield validated text deltas; success requires response.completed."""
        payload = self._payload(messages, json_schema=json_schema)
        profile = self.auth.active_profile()
        model = profile.get("selected_model") if isinstance(profile, dict) else None
        if not model:
            raise ChatGPTError("Select a model available to the connected ChatGPT account.",
                               code="model_required")
        payload["model"] = model
        if cancel is not None and not isinstance(cancel, Event):
            raise ValueError("invalid cancellation event")
        if cancel is not None and cancel.is_set():
            return
        try:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                              separators=(",", ":")).encode("utf-8")
        except (TypeError, ValueError, UnicodeError, RecursionError):
            raise ValueError("invalid Responses API request") from None
        if len(body) > MAX_REQUEST_BYTES:
            raise ValueError("Responses API request exceeds the configured size limit")
        token = self.auth.access_token(profile.get("profile_id"))
        request = urllib.request.Request(
            API_ORIGIN + "/v1/responses", data=body,
            headers={"Authorization": "Bearer " + token,
                     "Content-Type": "application/json",
                     "Accept": "text/event-stream"},
            method="POST",
        )
        total = 0
        complete = False
        content_seen = False
        event_name = ""
        data_lines: list[bytes] = []
        with self._usage_lock:
            self._last_usage = None
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                while True:
                    if cancel is not None and cancel.is_set():
                        return
                    line = response.readline(MAX_SSE_LINE_BYTES + 1)
                    if cancel is not None and cancel.is_set():
                        return
                    total += len(line)
                    if len(line) > MAX_SSE_LINE_BYTES or total > MAX_RESPONSE_BYTES:
                        raise ChatGPTError("ChatGPT response stream exceeds the configured size limit.",
                                           code="response_too_large")
                    if not line:
                        if data_lines:
                            for delta, terminal in self._event_content(event_name, data_lines):
                                if delta:
                                    content_seen = True
                                    yield delta
                                if terminal:
                                    complete = True
                        break
                    if line in (b"\n", b"\r\n"):
                        if data_lines:
                            for delta, terminal in self._event_content(event_name, data_lines):
                                if delta:
                                    content_seen = True
                                    yield delta
                                if terminal:
                                    complete = True
                            if complete:
                                break
                        event_name = ""
                        data_lines = []
                        continue
                    if line.startswith(b":"):
                        continue
                    field, sep, value = line.rstrip(b"\r\n").partition(b":")
                    if not sep:
                        continue
                    if value.startswith(b" "):
                        value = value[1:]
                    if field == b"event":
                        try:
                            event_name = value.decode("utf-8")
                        except UnicodeError:
                            raise ChatGPTError("ChatGPT returned an invalid event stream.",
                                               code="invalid_stream") from None
                    elif field == b"data":
                        data_lines.append(value)
            if not complete:
                raise ChatGPTError("ChatGPT stream ended before response.completed.", code="incomplete_stream")
            if not content_seen:
                raise ChatGPTError("ChatGPT completed without a text response.", code="empty_response")
        except ChatGPTError:
            raise
        except urllib.error.HTTPError as exc:
            raise self.auth._http_error(exc)
        except (urllib.error.URLError, TimeoutError, OSError, UnicodeError, ValueError, RecursionError):
            raise ChatGPTError("ChatGPT inference request failed.", code="network_error") from None

    @staticmethod
    def _payload(messages: list[dict[str, str]], *, json_schema: dict | None) -> dict:
        if (not isinstance(messages, list) or not 1 <= len(messages) <= 100 or
                any(not isinstance(item, dict) or set(item) != {"role", "content"} or
                    item.get("role") not in ("system", "developer", "user", "assistant") or
                    not isinstance(item.get("content"), str) or not item["content"].strip() or
                    len(item["content"]) > MAX_INPUT_CHARS for item in messages) or
                sum(len(item["content"]) for item in messages
                    if isinstance(item, dict) and isinstance(item.get("content"), str)) > MAX_INPUT_CHARS):
            raise ValueError("invalid chat messages")
        if json_schema is not None and not isinstance(json_schema, dict):
            raise ValueError("json_schema must be a dictionary")
        if json_schema is not None:
            try:
                schema_bytes = json.dumps(json_schema, ensure_ascii=False, allow_nan=False,
                                          separators=(",", ":")).encode("utf-8")
            except (TypeError, ValueError, UnicodeError, RecursionError):
                raise ValueError("invalid json_schema") from None
            if len(schema_bytes) > 500_000:
                raise ValueError("json_schema exceeds the configured size limit")
        instructions = "\n\n".join(item["content"] for item in messages if item["role"] == "system")
        input_items = [
            {"role": item["role"], "content": item["content"]}
            for item in messages if item["role"] != "system"
        ]
        if not input_items:
            raise ValueError("at least one user, developer, or assistant message is required")
        payload = {"model": "", "input": input_items, "store": False, "stream": True}
        if instructions:
            payload["instructions"] = instructions
        if json_schema is not None:
            payload["text"] = {"format": {"type": "json_schema", "name": "nexus_output",
                                            "strict": True, "schema": json_schema}}
        return payload

    def _event_content(self, event_name: str, data_lines: list[bytes]):
        try:
            raw = b"\n".join(data_lines)
            if raw == b"[DONE]":
                # This flow treats response.completed as the successful terminal event.
                return ()
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeError, json.JSONDecodeError, RecursionError):
            raise ChatGPTError("ChatGPT returned an invalid event stream.", code="invalid_stream") from None
        if not isinstance(payload, dict):
            raise ChatGPTError("ChatGPT returned an invalid event stream.", code="invalid_stream")
        event_type = payload.get("type", event_name)
        if event_type in ("error", "response.failed"):
            nested = payload.get("error")
            if not isinstance(nested, dict):
                response = payload.get("response")
                nested = response.get("error") if isinstance(response, dict) else None
            code = nested.get("code") if isinstance(nested, dict) else None
            raise ChatGPTError("ChatGPT inference failed.",
                               code=code if isinstance(code, str) and len(code) <= 128 else "response_failed")
        if event_type == "response.incomplete":
            response = payload.get("response")
            details = response.get("incomplete_details") if isinstance(response, dict) else None
            code = details.get("reason") if isinstance(details, dict) else None
            raise ChatGPTError("ChatGPT returned an incomplete response.",
                               code=code if isinstance(code, str) and len(code) <= 128 else "incomplete_response")
        if event_type == "response.output_text.delta":
            delta = payload.get("delta")
            if not isinstance(delta, str):
                raise ChatGPTError("ChatGPT returned an invalid text delta.", code="invalid_stream")
            return ((delta, False),)
        if event_type == "response.completed":
            response = payload.get("response")
            usage = response.get("usage") if isinstance(response, dict) else None
            cleaned_usage = None
            if isinstance(usage, dict):
                input_tokens = usage.get("input_tokens")
                output_tokens = usage.get("output_tokens")
                if (type(input_tokens) is int and input_tokens >= 0 and
                        type(output_tokens) is int and output_tokens >= 0):
                    cleaned_usage = {"input_tokens": input_tokens, "output_tokens": output_tokens}
            with self._usage_lock:
                self._last_usage = cleaned_usage
            return (("", True),)
        return ()

