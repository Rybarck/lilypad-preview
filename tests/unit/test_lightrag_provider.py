import asyncio
import unittest

from nexus.ai.lightrag_provider import LightRAGProviders


class Provider:
    chat_model = "chat"
    embedding_model = "embed"

    def chat(self, messages):
        self.messages = messages
        return "result"

    def embed(self, texts):
        return [[3.0, 4.0] for _ in texts]


class ProviderTests(unittest.TestCase):
    def test_model_adapter_and_change_detection(self):
        async def exercise():
            provider = Provider()
            adapter = LightRAGProviders(provider, provider)
            self.assertEqual(await adapter.discover_dimension(), 2)
            matrix = await adapter.embed(["a", "b"])
            self.assertEqual(matrix.shape, (2, 2))
            self.assertAlmostEqual(float(matrix[0, 0]), .6, places=5)
            self.assertEqual(await adapter.complete("input", system_prompt="system"), "result")
            self.assertEqual(provider.messages, [{"role": "system", "content": "system"}, {"role": "user", "content": "input"}])
            provider.embedding_model = "changed"
            with self.assertRaises(ValueError):
                await adapter.embed(["a"])
        asyncio.run(exercise())

    def test_rejects_bad_vectors(self):
        class Broken(Provider):
            def embed(self, texts):
                return [[float("nan"), 1]]
        with self.assertRaises(ValueError):
            asyncio.run(LightRAGProviders(Broken(), Broken()).discover_dimension())
