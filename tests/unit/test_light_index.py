import asyncio
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from nexus.atlas.light_index import update_graph
from nexus.local_lab import LocalLab


@unittest.skipUnless(os.getenv("NEXUS_TEST_LIGHTRAG") == "1" and importlib.util.find_spec("lightrag"),
                     "requires opt-in local LightRAG dependency")
class RealLightRAGTests(unittest.TestCase):
    @unittest.skipUnless(os.getenv("NEXUS_TEST_LOCAL_EMBEDDINGS") == "1", "requires cached local embeddings")
    def test_slow_codex_indexing_keeps_http_responsive_for_multiple_sources(self):
        from nexus.ai.codex_legacy import CodexLegacyProvider
        from nexus.studio.server import StudioServer
        import http.client
        import json
        import threading
        import time
        started, release = threading.Event(), threading.Event()
        class Session:
            def stream(self, model, messages, **kwargs):
                started.set()
                if not release.wait(20):
                    raise RuntimeError("test timeout")
                yield ("entity<|#|>CONTA<|#|>concept<|#|>Conta corporativa\n"
                       "entity<|#|>MFA<|#|>concept<|#|>Autenticação multifator\n"
                       "relation<|#|>CONTA<|#|>MFA<|#|>segurança<|#|>MFA protege a conta\n<|COMPLETE|>")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            server = StudioServer(0, conversation_db=Path(directory) / "studio.sqlite", knowledge_linking=True)
            server.ai_embedding_provider.cache_dir = Path.cwd() / ".nexus-data" / "embedding-models"
            server._ai_providers["codex_legacy"] = CodexLegacyProvider(Session(), "selected-codex", embedding_provider=lambda: server.ai_embedding_provider)
            server.activate_provider("codex_legacy")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def request(method, path, body=None):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                headers = {"Origin": f"http://127.0.0.1:{server.server_port}", "X-Nexus-Token": server.token,
                           "Content-Type": "application/json"}
                conn.request(method, path, json.dumps(body) if body is not None else None, headers)
                response = conn.getresponse()
                value = json.loads(response.read())
                conn.close()
                return response.status, value
            try:
                self.assertEqual(request("POST", "/api/documents", {"name": "one.md", "text": "Conta exige aprovação."})[0], 200)
                self.assertEqual(request("POST", "/api/index/start", {})[0], 200)
                self.assertTrue(started.wait(15))
                self.assertEqual(request("GET", "/api/session")[0], 200)
                self.assertEqual(request("POST", "/api/atlas", {})[0], 200)
                self.assertEqual(request("POST", "/api/documents", {"name": "two.md", "text": "MFA protege a conta."})[0], 200)
                self.assertEqual(request("POST", "/api/index/start", {})[0], 200)
                release.set()
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    status = request("GET", "/api/index/status")[1]
                    if status["state"] in ("ready", "error"):
                        break
                    time.sleep(.05)
                self.assertEqual(status["state"], "ready", status)
                self.assertEqual(len(request("GET", "/api/session")[1]["documents"]), 2)
            finally:
                release.set()
                server.shutdown(); server.server_close(); thread.join()
                server._index_queue.join()

    @unittest.skipUnless(os.getenv("NEXUS_TEST_LOCAL_EMBEDDINGS") == "1", "requires cached local embeddings")
    def test_connected_chatgpt_adapter_indexes_using_real_local_embeddings(self):
        from unittest.mock import patch
        from tests.unit.test_local_embeddings import FakeManager
        from nexus.studio.server import StudioServer
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            server = StudioServer(0, conversation_db=Path(directory) / "studio.sqlite",
                                  chatgpt_manager=FakeManager(), knowledge_linking=True)
            try:
                server.ai_embedding_provider.cache_dir = Path.cwd() / ".nexus-data" / "embedding-models"
                output = ("entity<|#|>CONTA<|#|>concept<|#|>Conta corporativa\n"
                          "entity<|#|>MFA<|#|>concept<|#|>Autenticação multifator\n"
                          "relation<|#|>CONTA<|#|>MFA<|#|>segurança<|#|>MFA protege a conta\n<|COMPLETE|>")
                with patch.object(server.ai_provider, "chat", return_value=output) as chat:
                    lab = LocalLab()
                    lab.add("fonte.md", "A conta corporativa exige MFA para acesso seguro.")
                    server.replace_corpus(lab)
                    self.assertGreater(chat.call_count, 0)
                    self.assertTrue(server.knowledge_graph()["nodes"])
            finally:
                server.server_close()

    @unittest.skipUnless(os.getenv("NEXUS_TEST_LOCAL_EMBEDDINGS") == "1", "requires cached local embeddings")
    def test_connected_codex_adapter_indexes_using_real_local_embeddings(self):
        from nexus.ai.codex_legacy import CodexLegacyProvider
        from nexus.studio.server import StudioServer
        class Session:
            calls = []
            def stream(self, model, messages, **kwargs):
                self.calls.append(model)
                yield ("entity<|#|>CONTA<|#|>concept<|#|>Conta corporativa\n"
                       "entity<|#|>MFA<|#|>concept<|#|>Autenticação multifator\n"
                       "relation<|#|>CONTA<|#|>MFA<|#|>segurança<|#|>MFA protege a conta\n<|COMPLETE|>")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            server = StudioServer(0, conversation_db=Path(directory) / "studio.sqlite", knowledge_linking=True)
            try:
                server.ai_embedding_provider.cache_dir = Path.cwd() / ".nexus-data" / "embedding-models"
                session = Session()
                server._ai_providers["codex_legacy"] = CodexLegacyProvider(session, "selected-codex", embedding_provider=lambda: server.ai_embedding_provider)
                server.activate_provider("codex_legacy")
                lab = LocalLab()
                lab.add("fonte.md", "A conta corporativa exige MFA para acesso seguro.")
                server.replace_corpus(lab)
                self.assertEqual(session.calls, ["selected-codex"])
                self.assertTrue(server.knowledge_graph()["nodes"])
            finally:
                server.server_close()

    def test_native_index_extracts_and_removes_synthetic_document(self):
        class Provider:
            chat_model = "fake-chat"
            embedding_model = "fake-embed"
            fail = False
            def embed(self, texts):
                if self.fail:
                    raise RuntimeError("synthetic provider failure")
                return [[1.0, 0.5, 0.1] for _ in texts]
            def chat(self, messages):
                return ("entity<|#|>CONTA<|#|>concept<|#|>Conta corporativa\n"
                        "entity<|#|>MFA<|#|>concept<|#|>Autenticação multifator\n"
                        "relation<|#|>CONTA<|#|>MFA<|#|>segurança<|#|>MFA protege a conta\n<|COMPLETE|>")
        async def exercise(directory):
            lab = LocalLab()
            lab.add("a.md", "A conta corporativa exige MFA para acesso seguro.")
            provider = Provider()
            graph = await update_graph(directory, lab._documents, {}, provider, provider)
            self.assertTrue(graph["nodes"])
            self.assertTrue(any(node["evidence"] for node in graph["nodes"]))
            empty = await update_graph(directory, [], graph["documents"], provider, provider)
            self.assertEqual(empty["documents"], {})
            self.assertEqual(empty["nodes"], [])
        with tempfile.TemporaryDirectory() as directory:
            asyncio.run(exercise(Path(directory)))

    def test_studio_stages_incremental_graph_and_restores_it(self):
        from nexus.studio.server import StudioServer
        from nexus.atlas.light_retrieval import expand_hits
        from nexus.ai.retrieval import SearchHit
        class Provider:
            chat_model = "fake-chat"
            embedding_model = "fake-embed"
            fail = False
            def embed(self, texts):
                if self.fail:
                    raise RuntimeError("synthetic provider failure")
                return [[1.0, 0.5, 0.1] for _ in texts]
            def chat(self, messages):
                return ("entity<|#|>CONTA<|#|>concept<|#|>Conta corporativa\n"
                        "entity<|#|>MFA<|#|>concept<|#|>Autenticação multifator\n"
                        "relation<|#|>CONTA<|#|>MFA<|#|>segurança<|#|>MFA protege a conta\n<|COMPLETE|>")
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            path = Path(directory) / "studio.sqlite"
            provider = Provider()
            server = StudioServer(0, ai_provider=provider, conversation_db=path, knowledge_linking=True)
            try:
                lab = LocalLab()
                lab.add("a.md", "Uma conta corporativa requer aprovação do gestor.")
                server.replace_corpus(lab)
                second = LocalLab()
                first = lab._documents[0]
                second.add(first.name, first.parsed.text, node_id=first.node_id)
                second.add("b.md", "MFA protege o acesso à conta corporativa.")
                old_snapshot = server.knowledge["directory"]
                provider.fail = True
                with self.assertRaises(RuntimeError):
                    server.replace_corpus(second)
                self.assertEqual(server.knowledge["directory"], old_snapshot)
                self.assertEqual(len(server.lab._documents), 1)
                self.assertEqual(len(server.corpus_store.load()._documents), 1)
                provider.fail = False
                server.replace_corpus(second)
                graph = server.knowledge_graph()
                import http.client
                import json
                import threading
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                    connection.request("POST", "/api/atlas", "{}", {"Origin": f"http://127.0.0.1:{server.server_port}",
                                       "X-Nexus-Token": server.token, "Content-Type": "application/json"})
                    response = connection.getresponse()
                    view = json.loads(response.read())
                    connection.close()
                    self.assertEqual(response.status, 200)
                    self.assertEqual({n["id"] for n in view["knowledge_graph"]["nodes"]}, {n["id"] for n in graph["nodes"]})
                    self.assertTrue(any(n["evidence"] for n in view["knowledge_graph"]["nodes"]))
                finally:
                    server.shutdown(); thread.join()
                chunk = server.lab._documents[0].parsed.chunks[0]
                seed = SearchHit(chunk.evidence, chunk.text, 1, 1, 1)
                hits, paths = expand_hits((seed,), graph, server.lab._documents, limit=5)
                self.assertTrue(paths)
                self.assertEqual(len({hit.evidence.document_revision_id for hit in hits}), 2)
                from nexus.conversation.agent import _search
                class CapturedIndex:
                    graph_paths = paths
                    def search(self, *args, **kwargs):
                        return hits
                class AnswerProvider:
                    def chat(self, messages, **kwargs):
                        return '{"claims":[{"text":"A aprovação e o MFA aparecem nas fontes.","sources":[0,1]}],"gaps":[]}'
                answer = _search(AnswerProvider(), CapturedIndex(), "Quais requisitos de acesso?")
                self.assertEqual(len(answer.claims[0].evidence), 2)
                self.assertTrue(any(activity.tool == "graph_expansion" for activity in answer.activities))
                changed = LocalLab()
                changed.add(first.name, first.parsed.text, node_id=first.node_id)
                other = server.lab._documents[1]
                changed.add(other.name, "MFA atualizado protege a conta corporativa.", node_id=other.node_id)
                old_hash = graph["documents"][other.node_id]
                server.replace_corpus(changed)
                self.assertNotEqual(server.knowledge_graph()["documents"][other.node_id], old_hash)
            finally:
                server.server_close()
            server = StudioServer(0, ai_provider=Provider(), conversation_db=path, knowledge_linking=True)
            try:
                self.assertEqual(len(server.knowledge_graph()["documents"]), 2)
                remaining = LocalLab()
                doc = server.lab._documents[1]
                remaining.add(doc.name, doc.parsed.text, node_id=doc.node_id)
                server.replace_corpus(remaining)
                self.assertEqual(len(server.knowledge_graph()["documents"]), 1)
                self.assertNotIn(first.node_id, server.knowledge_graph()["documents"])
            finally:
                server.server_close()
