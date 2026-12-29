"""Adapters from local Nexus providers to the LightRAG async callable API.

Only use on a fully pre-authorized, non-sensitive corpus. These adapters do not
perform authorization, track costs, or validate an extracted claim.
"""
from __future__ import annotations

import asyncio
from typing import Any

from nexus.ai.retrieval import BATCH_SIZE, _vectors


class LightRAGProviders:
    """Bind one generation provider and one immutable embedding configuration."""

    def __init__(self, chat_provider: object, embedding_provider: object) -> None:
        if not callable(getattr(chat_provider, "chat", None)) or not callable(getattr(embedding_provider, "embed", None)):
            raise ValueError("chat and embedding providers are required")
        self.chat_provider = chat_provider
        self.embedding_provider = embedding_provider
        self.embedding_model = getattr(embedding_provider, "embedding_model", None)
        self.chat_model = getattr(chat_provider, "chat_model", None)
        self.dimension: int | None = None

    def _check_configuration(self) -> None:
        if (getattr(self.embedding_provider, "embedding_model", None) != self.embedding_model or
                getattr(self.chat_provider, "chat_model", None) != self.chat_model):
            raise ValueError("provider model changed; rebuild the index")

    async def discover_dimension(self) -> int:
        self._check_configuration()
        value = await asyncio.to_thread(self.embedding_provider.embed, ["Nexus embedding dimension"])
        _, dimension = _vectors(value, 1, None)
        self.dimension = dimension
        return dimension

    async def embed(self, texts: list[str]) -> Any:
        """Return one finite, normalized vector per input as a NumPy matrix."""
        self._check_configuration()
        if self.dimension is None:
            raise ValueError("embedding dimension has not been discovered")
        if not isinstance(texts, list) or any(not isinstance(t, str) or not t.strip() for t in texts):
            raise ValueError("invalid embedding inputs")
        import numpy as np
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)
        vectors = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start:start + BATCH_SIZE]
            raw = await asyncio.to_thread(self.embedding_provider.embed, batch)
            normalized, _ = _vectors(raw, len(batch), self.dimension)
            vectors.extend(normalized)
        return np.asarray(vectors, dtype=np.float32)

    async def complete(self, prompt: str, system_prompt: str | None = None,
                       history_messages: list[dict[str, str]] | None = None, **kwargs: object) -> str:
        self._check_configuration()
        if kwargs.get("stream"):
            raise ValueError("streaming is not supported for LightRAG extraction")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("invalid model prompt")
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        for message in history_messages or []:
            if (not isinstance(message, dict) or message.get("role") not in ("user", "assistant") or
                    not isinstance(message.get("content"), str) or not message["content"].strip()):
                raise ValueError("invalid LightRAG history")
            messages.append({"role": message["role"], "content": message["content"]})
        messages.append({"role": "user", "content": prompt})
        result = await asyncio.to_thread(self.chat_provider.chat, messages)
        if not isinstance(result, str) or not result.strip():
            raise ValueError("provider returned an empty completion")
        return result

    async def embedding_function(self) -> Any:
        """Construct the real LightRAG EmbeddingFunc after probing dimensions."""
        try:
            from lightrag.utils import EmbeddingFunc
        except ImportError as exc:
            raise RuntimeError("install nexus-organizational-engine[knowledge-linking]") from exc
        dimension = await self.discover_dimension()
        # LightRAG deep-copies its config. A bound method would recursively
        # copy the provider, including its locks and ONNX inference session.
        async def embed(texts: list[str]) -> Any:
            return await self.embed(texts)
        return EmbeddingFunc(embedding_dim=dimension, max_token_size=512,
                             model_name=self.embedding_model, func=embed)
