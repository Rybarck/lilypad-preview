import http.client
import base64
import contextlib
import io
import json
import os
import socket
import threading
import time
import unittest
import sys
from unittest.mock import patch

from nexus.ai.ollama import OllamaError
from nexus.studio.server import StudioServer, main


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.server = StudioServer(0, request_timeout=0.3)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response.status, data

    def test_atlas_tracks_explicit_links_after_corpus_changes(self):
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token,
                   "Content-Type": "application/json"}
        def post(path, body):
            status, data = self.request("POST", path, json.dumps(body), headers)
            self.assertEqual(status, 200)
            return json.loads(data)
        source = post("/api/documents", {"name": "source.md", "text": "[[destino]]"})
        before = post("/api/atlas", {})
        self.assertEqual(before["unresolved_links"][source["node_id"]], {"destino": 1})
        target = post("/api/documents", {"name": "destino.md", "text": "Conteúdo."})
        after = post("/api/atlas", {})
        self.assertEqual(after["resolved_links"][source["node_id"]], {target["node_id"]: 1})
        self.assertEqual(after["backlinks"][target["node_id"]], {source["node_id"]: 1})
        self.assertEqual(after["explicit_links"][0]["source_id"], source["node_id"])

    def test_local_workflow_and_cross_origin_denial(self):
        status, data = self.request("GET", "/api/session")
        self.assertEqual(status, 200)
        token = json.loads(data)["token"]
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": token, "Content-Type": "application/json"}
        self.assertEqual(self.request("POST", "/api/demo", "{}", headers | {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.request("POST", "/api/demo", "{}", headers | {"X-Nexus-Token": "bad"})[0], 403)
        self.assertEqual(self.request("GET", "/api/session", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.request("POST", "/api/demo", "{}", headers)[0], 200)
        status, data = self.request("POST", "/api/search", json.dumps({"query": "MFA"}), headers)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["results"])
        status, data = self.request("POST", "/api/search", json.dumps({"query": "MFA", "strategy": "bm25"}), headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["strategy"], "bm25")
        self.assertTrue(json.loads(data)["results"])
        status, data = self.request("POST", "/api/candidates", "{}", headers)
        self.assertEqual(status, 200)
        candidates = json.loads(data)["candidates"]
        self.assertTrue(candidates)
        self.assertTrue(all(item["status"] == "candidate" for item in candidates))
        status, data = self.request("POST", "/api/atlas", "{}", headers)
        self.assertEqual(status, 200)
        atlas = json.loads(data)
        self.assertEqual(len(atlas["documents"]), 5)
        self.assertEqual(len(atlas["fragments"]), 5)
        self.assertTrue(all(item["span"]["document_revision_id"] for item in atlas["fragments"]))
        self.assertEqual(self.request("GET", "/")[0], 200)

    def test_workspace_routes_serve_chat_on_direct_load(self):
        for path in ("/fontes", "/mapa"):
            with self.subTest(path=path):
                status, data = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertIn(b'id="sources-view"', data)
                self.assertIn(b'id="atlas-view"', data)

    def test_frog_asset_is_served_from_the_local_studio(self):
        status, data = self.request("GET", "/frog.js")
        self.assertEqual(status, 200)
        self.assertIn(b"NexusFrog", data)

    def test_codex_legacy_model_selection_and_disconnect(self):
        class FakeCodex:
            def status(self):
                return {"connected": True, "plan": "free", "login_state": "connected"}
            def models(self):
                return [{"id": "synthetic-model", "name": "Synthetic model"}]
            def disconnect(self):
                pass
            def close(self):
                pass
        self.server.codex_legacy = FakeCodex()
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token,
                   "Content-Type": "application/json"}
        self.assertEqual(self.request("POST", "/api/codex-legacy/select", '{"model":"other"}', headers)[0], 400)
        self.assertEqual(self.request("POST", "/api/codex-legacy/models", "{}", headers)[0], 200)
        self.assertEqual(self.request("POST", "/api/codex-legacy/select", '{"model":"synthetic-model"}', headers)[0], 200)
        self.assertEqual(self.server.ai_provider_name, "codex_legacy")
        self.assertTrue(self.server.ai_ready())
        self.assertEqual(self.request("POST", "/api/codex-legacy/disconnect", "{}", headers)[0], 200)
        self.assertFalse(self.server.ai_ready())

    def test_import_docx_text_into_search_and_candidate_map(self):
        try:
            from docx import Document
        except ImportError:
            self.skipTest("python-docx não instalado")
        doc = Document(); doc.add_paragraph("Entrega requer registro.")
        buffer = io.BytesIO(); doc.save(buffer)
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token,
                   "Content-Type": "application/json"}
        payload = json.dumps({"name": "fonte.docx", "data": base64.b64encode(buffer.getvalue()).decode("ascii")})
        self.assertEqual(self.request("POST", "/api/parse-file", payload, headers | {"Origin": "http://evil.example"})[0], 403)
        code, data = self.request("POST", "/api/parse-file", payload, headers)
        self.assertEqual(code, 200, data)
        text = json.loads(data)["text"]
        self.assertEqual(self.server.lab.documents(), [])
        self.assertEqual(self.request("POST", "/api/documents", json.dumps({"name": "fonte.docx", "text": text}), headers)[0], 200)
        self.assertEqual(json.loads(self.request("POST", "/api/search", '{"query":"registro"}', headers)[1])["results"][0]["text"], text)
        candidate = json.loads(self.request("POST", "/api/candidates", "{}", headers)[1])["candidates"][0]
        self.assertEqual((candidate["document"], candidate["text"]), ("fonte.docx", text))
        self.assertEqual(self.request("POST", "/api/parse-file", '{"name":"bad.pdf","data":"%%%"}', headers)[0], 400)
        self.assertEqual(len(self.server.lab.documents()), 1)

    def test_suggestions_are_derived_from_current_candidate_sources(self):
        self.assertEqual(self.request("GET", "/api/suggestions")[0], 403)
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token,
                   "Content-Type": "application/json"}
        self.assertEqual(json.loads(self.request("GET", "/api/suggestions", headers=headers)[1])["suggestions"], [])
        self.assertEqual(self.request("POST", "/api/documents",
                                      json.dumps({"name": "regra.txt", "text": "liberação requer registro."}), headers)[0], 200)
        suggestions = json.loads(self.request("GET", "/api/suggestions", headers=headers)[1])["suggestions"]
        self.assertEqual(suggestions, ["Quais requisitos candidatos existem para liberação?"])

    def test_json_escaping_does_not_break_document_byte_limit(self):
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token, "Content-Type": "application/json"}
        body = json.dumps({"name": "control.txt", "text": "x" + "\u0001" * 199999})
        status, data = self.request("POST", "/api/documents", body, headers)
        self.assertEqual(status, 200, data)
        self.assertEqual(json.loads(data)["bytes"], 200000)

    def test_incomplete_header_and_body_do_not_block_next_request(self):
        host = f"127.0.0.1:{self.port}"
        cases = (
            b"GET / HTTP/1.1\r\nHost: " + host.encode(),
            (f"POST /api/search HTTP/1.1\r\nHost: {host}\r\n"
             f"Origin: http://{host}\r\nX-Nexus-Token: {self.server.token}\r\n"
             "Content-Type: application/json\r\nContent-Length: 100\r\n\r\n{").encode(),
        )
        for partial in cases:
            with self.subTest(partial=partial[:4]), socket.create_connection(("127.0.0.1", self.port), timeout=2) as peer:
                peer.settimeout(2)
                peer.sendall(partial)
                try:
                    first = peer.recv(1)
                    if first:
                        # Depending on Windows socket timing the incomplete
                        # body may be rejected with HTTP 400 before shutdown.
                        status = first
                        while not status.endswith(b"\n") and len(status) < 128:
                            try:
                                chunk = peer.recv(1)
                            except (ConnectionResetError, ConnectionAbortedError):
                                break
                            if not chunk:
                                break
                            status += chunk
                        allowed = (b"HTTP/1.0 400 Bad Request\r\n", b"HTTP/1.0 503 Service Unavailable\r\n")
                        self.assertTrue(any(expected.startswith(status) for expected in allowed), status)
                except (ConnectionResetError, ConnectionAbortedError):
                    pass  # Windows may reset or abort an interrupted partial request.
            self.assertEqual(self.request("GET", "/api/session")[0], 200)

    def test_slow_header_cannot_extend_absolute_deadline(self):
        host = f"127.0.0.1:{self.port}"
        stopped = threading.Event()
        with socket.create_connection(("127.0.0.1", self.port), timeout=2) as peer:
            peer.settimeout(2)
            peer.sendall(f"GET / HTTP/1.1\r\nHost: {host}\r\nX-Slow: ".encode())

            def trickle():
                while not stopped.wait(0.04):
                    try:
                        peer.sendall(b"x")
                    except OSError:
                        break

            sender = threading.Thread(target=trickle, daemon=True)
            sender.start()
            started = time.monotonic()
            try:
                try:
                    self.assertEqual(peer.recv(1), b"")
                except (ConnectionResetError, ConnectionAbortedError):
                    pass  # A reset or abort also confirms the connection was closed.
                self.assertLess(time.monotonic() - started, 1.5)
            finally:
                stopped.set()
                sender.join(timeout=1)
        self.assertEqual(self.request("GET", "/api/session")[0], 200)

    def test_search_forwards_strategy_and_keeps_default(self):
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token, "Content-Type": "application/json"}
        with patch.object(self.server.lab, "search", return_value={}) as search:
            self.assertEqual(self.request("POST", "/api/search", '{"query":"conta"}', headers)[0], 200)
            search.assert_called_with("conta", 5, strategy="lexical_overlap")
            self.assertEqual(self.request("POST", "/api/search", '{"query":"conta","limit":3,"strategy":"other"}', headers)[0], 200)
            search.assert_called_with("conta", 3, strategy="other")

    def test_compare_searches_same_corpus_query_and_limit(self):
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token, "Content-Type": "application/json"}
        self.assertEqual(self.request("POST", "/api/demo", "{}", headers)[0], 200)
        status, data = self.request("POST", "/api/compare", json.dumps({"query": "conta corporativa", "limit": 2}), headers)
        self.assertEqual(status, 200)
        searches = json.loads(data)["searches"]
        self.assertEqual([s["strategy"] for s in searches], ["lexical_overlap", "bm25"])
        for search in searches:
            expected = self.server.lab.search("conta corporativa", 2, strategy=search["strategy"])
            self.assertEqual(search["results"], expected["results"])
            self.assertLessEqual(len(search["results"]), 2)
            self.assertGreaterEqual(search["latency_ms"], 0)
        status, data = self.request("POST", "/api/compare", '{"query":"inexistente"}', headers)
        self.assertEqual(status, 200)
        self.assertTrue(all(s["status"] == "not_found" for s in json.loads(data)["searches"]))
        self.assertEqual(self.request("POST", "/api/compare", '{"query":""}', headers)[0], 400)
        self.assertEqual(self.request("POST", "/api/compare", '{"query":"x","limit":true}', headers)[0], 400)

    def test_optional_ai_runs_real_pipeline_with_fake_provider_and_invalidates_index(self):
        class FakeProvider:
            embedding_model = "test-double"
            def __init__(self):
                self.calls = []
            def embed(self, texts):
                self.calls.append(list(texts))
                return [[1.0, 0.5] for _ in texts]
            def chat(self, messages, *, json_schema=None):
                return json.dumps({"claims": [{"text": "Candidato de resposta", "sources": [0]}], "gaps": []})
        provider = FakeProvider()
        self.server.ai_provider = provider
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token, "Content-Type": "application/json"}
        self.assertTrue(json.loads(self.request("GET", "/api/session")[1])["ai_enabled"])
        self.assertEqual(self.request("POST", "/api/demo", "{}", headers)[0], 200)
        status, data = self.request("POST", "/api/ai/answer", '{"query":"conta","strategy":"hybrid"}', headers)
        self.assertEqual(status, 200, data)
        result = json.loads(data)
        self.assertTrue(result["results"])
        self.assertEqual(result["answer"]["claims"][0]["evidence"][0]["evidence_id"], result["results"][0]["span"]["evidence_id"])
        self.assertGreaterEqual(len(provider.calls), 2)  # index and query
        index = self.server.ai_index
        status, data = self.request("POST", "/api/ai/search", '{"query":"conta","strategy":"dense"}', headers)
        self.assertEqual(status, 200, data)
        self.assertIs(self.server.ai_index, index)
        self.assertEqual(self.request("POST", "/api/documents", '{"name":"test.txt","text":"fonte nova"}', headers)[0], 200)
        self.assertIsNone(self.server.ai_index)
        self.assertEqual(self.request("POST", "/api/ai/search", None, headers | {"Origin": "http://evil.example"})[0], 403)

    def test_ai_unconfigured_and_provider_failure_are_sanitized(self):
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token, "Content-Type": "application/json"}
        body = '{"query":"segredo","strategy":"dense"}'
        self.assertEqual(self.request("POST", "/api/ai/search", body, headers)[0], 400)
        class Failing:
            def embed(self, texts):
                raise OllamaError("private content")
        self.server.ai_provider = Failing()
        self.assertEqual(self.request("POST", "/api/demo", "{}", headers)[0], 200)
        status, data = self.request("POST", "/api/ai/search", body, headers)
        self.assertEqual(status, 502)
        self.assertNotIn("private content", data.decode())
        self.assertNotIn("segredo", data.decode())

    def test_openrouter_catalog_selection_and_secret_stays_server_side(self):
        class FakeProvider:
            def list_models(self):
                return [{"id": "chat/a", "name": "Chat A", "private": "secret-value"}]
            def list_embedding_models(self):
                return [{"id": "embed/a", "name": "Embed A"}]
        self.server.ai_provider = FakeProvider()
        self.server.ai_provider_name = "openrouter"
        self.server.ai_factory = lambda chat, embedding: FakeProvider()
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token, "Content-Type": "application/json"}
        state = json.loads(self.request("GET", "/api/session")[1])
        self.assertFalse(state["ai_enabled"])
        self.assertEqual(state["ai_provider"], "openrouter")
        status, data = self.request("POST", "/api/ai/models", None, headers | {"Origin": "http://evil.example"})
        self.assertEqual(status, 403)
        status, data = self.request("POST", "/api/ai/models", "{}", headers)
        self.assertEqual(status, 200, data)
        self.assertNotIn(b"secret-value", data)
        self.assertEqual(json.loads(data)["chat_models"], [{"id": "chat/a", "name": "Chat A"}])
        self.assertEqual(self.request("POST", "/api/ai/models/select", '{"chat_model":"evil","embedding_model":"embed/a"}', headers)[0], 400)
        self.server.ai_index = object()
        status, data = self.request("POST", "/api/ai/models/select", '{"chat_model":"chat/a","embedding_model":"embed/a"}', headers)
        self.assertEqual(status, 200, data)
        self.assertTrue(json.loads(data)["ai_enabled"])
        self.assertIsNone(self.server.ai_index)
        self.assertNotIn(b"secret-value", self.request("GET", "/api/session")[1])

    def test_openrouter_catalog_failure_does_not_leak(self):
        class BadProvider:
            def list_models(self):
                raise RuntimeError("key secret-value")
        self.server.ai_provider = BadProvider()
        self.server.ai_provider_name = "openrouter"
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token, "Content-Type": "application/json"}
        status, data = self.request("POST", "/api/ai/models", "{}", headers)
        self.assertEqual(status, 502)
        self.assertNotIn(b"secret-value", data)

    def test_openrouter_cli_reads_key_only_from_environment(self):
        output = io.StringIO()
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "secret-value"}), \
             patch.object(sys, "argv", ["studio", "--provider", "openrouter"]), \
             patch("nexus.ai.openrouter.OpenRouterProvider") as provider, \
             patch("nexus.studio.server.StudioServer"), contextlib.redirect_stdout(output):
            main()
        provider.assert_called_once_with(api_key="secret-value", chat_model=None, embedding_model=None, timeout=60.0)
        self.assertNotIn("secret-value", output.getvalue())


if __name__ == "__main__":
    unittest.main()
