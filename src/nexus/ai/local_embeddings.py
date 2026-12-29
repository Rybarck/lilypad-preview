"""Local multilingual embeddings for Studio providers without vector APIs.

The pretrained model runs on CPU; documents are not sent to the model host.
Downloading model weights may require network access the first time.
"""
from __future__ import annotations

from pathlib import Path
import os
from threading import Lock

# Keep numerical runtimes from consuming all cores during background indexing.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class LocalEmbeddingProvider:
    embedding_model = MODEL

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir)
        self._model = None
        self._lock = Lock()

    def embed(self, texts: list[str]) -> list[list[float]]:
        if (not isinstance(texts, list) or not 1 <= len(texts) <= 32 or
                any(not isinstance(text, str) or not text.strip() for text in texts)):
            raise ValueError("invalid local embedding inputs")
        with self._lock:
            if self._model is None:
                try:
                    from fastembed import TextEmbedding
                except ImportError as exc:
                    raise ValueError("Instale o extra local-embeddings para usar embeddings locais.") from exc
                try:
                    self.cache_dir.mkdir(parents=True, exist_ok=True)
                    options = {"model_name": MODEL, "cache_dir": str(self.cache_dir), "threads": 1,
                               "cuda": False, "providers": ["CPUExecutionProvider"]}
                    try:
                        self._model = TextEmbedding(**options, local_files_only=True)
                    except (OSError, ValueError, RuntimeError):
                        self._model = TextEmbedding(**options, local_files_only=False)
                except Exception as exc:
                    raise ValueError("Modelo de embeddings local indisponível; verifique a conexão para baixar o modelo na primeira utilização.") from exc
            return [vector.tolist() for vector in self._model.embed(texts, batch_size=32)]
