import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from nexus.ai.local_embeddings import LocalEmbeddingProvider, MODEL
from nexus.studio.server import StudioServer


class Vector:
    def tolist(self):
        return [0.25, 0.75]


class FakeEmbeddingModel:
    def embed(self, texts, batch_size):
        return iter(Vector() for _ in texts)


class FakeManager:
    def preferred_generation_provider(self): return None
    def active_profile(self): return {"selected_model": "connected-chat", "profile_id": "synthetic"}
    def _plan_allowed(self, profile): return True
    def access_token(self, profile=None): return "unused"
    def close(self): pass


class LocalProviderTests(unittest.TestCase):
    def test_connected_chatgpt_uses_local_embeddings_without_recursion(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            server = StudioServer(0, conversation_db=Path(directory) / "state.sqlite",
                                  chatgpt_manager=FakeManager(), knowledge_linking=True)
            try:
                self.assertEqual(server.ai_provider_name, "chatgpt")
                self.assertIs(server.ai_embedding_provider, server._local_embedding_provider)
                self.assertEqual(server.ai_embedding_provider.embedding_model, MODEL)
                self.assertEqual(server.ai_models, ("connected-chat", MODEL))
                server.ai_embedding_provider._model = FakeEmbeddingModel()
                self.assertEqual(server.ai_provider.embed(["teste"]), [[0.25, 0.75]])
            finally:
                server.server_close()

    def test_connected_codex_uses_same_local_embedding_provider(self):
        from nexus.ai.codex_legacy import CodexLegacyProvider
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            server = StudioServer(0, conversation_db=Path(directory) / "state.sqlite", knowledge_linking=True)
            try:
                codex = CodexLegacyProvider(object(), "selected-codex", embedding_provider=lambda: server.ai_embedding_provider)
                server._ai_providers["codex_legacy"] = codex
                server.ai_embedding_provider = object()
                server.activate_provider("codex_legacy")
                self.assertIs(server.ai_embedding_provider, server._local_embedding_provider)
                server.ai_embedding_provider._model = FakeEmbeddingModel()
                self.assertIs(server.ai_provider, codex)
                self.assertEqual(codex.embed(["teste"]), [[0.25, 0.75]])
            finally:
                server.server_close()

    @unittest.skipUnless(os.getenv("NEXUS_TEST_LOCAL_EMBEDDINGS") == "1" and importlib.util.find_spec("fastembed"),
                         "requires opt-in cached local embedding model")
    def test_pretrained_multilingual_model_runs_locally(self):
        provider = LocalEmbeddingProvider(Path.cwd() / ".nexus-data" / "embedding-models")
        vectors = provider.embed(["Acesso exige aprovação.", "O orçamento pertence ao setor financeiro."])
        self.assertEqual([len(row) for row in vectors], [384, 384])
        self.assertNotEqual(vectors[0], vectors[1])
