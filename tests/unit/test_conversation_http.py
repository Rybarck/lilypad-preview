"""HTTP integration against a local synthetic workspace; model is a test double."""
import http.client
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from nexus.conversation.agent import Activity, AgentResult
from nexus.studio.server import StudioServer


class ConversationHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.path = Path(self.temp.name) / "chat.sqlite3"
        self.start_server()

    def start_server(self):
        self.server = StudioServer(0, ai_provider=object(), conversation_db=self.path)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-Nexus-Token": self.server.token,
                        "Content-Type": "application/json"}

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(3)

    def tearDown(self):
        self.stop_server()
        self.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, json.dumps(body) if body is not None else None, headers or {})
        response = conn.getresponse()
        result = response.status, json.loads(response.read())
        conn.close()
        return result

    def test_chatgpt_attachment_search_with_and_without_separate_embeddings(self):
        from nexus.conversation.agent import _search

        class Generator:
            def embed(self, texts):
                raise AssertionError("generation provider must not embed")
            def chat(self, messages, *, json_schema=None):
                return '{"claims":[{"text":"O padrão contém um assunto.","sources":[0]}],"gaps":[]}'

        class Embedder:
            embedding_model = "synthetic"
            def embed(self, texts):
                return [[1.0, 0.5] for _ in texts]

        self.server.ai_provider = Generator()
        self.server.ai_provider_name = "chatgpt"
        def fake_turn(provider, index, message, history, **kwargs):
            return _search(provider, index, "padrão email assunto")
        with patch.object(self.server, "ai_ready", return_value=True), patch("nexus.conversation.agent.run_turn", side_effect=fake_turn):
            for embedder in (None, Embedder()):
                self.server.ai_embedding_provider = embedder
                self.server.ai_index = None
                conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
                body = {"message": "Consulte o arquivo", "attachments": [{"name": "exemplo.txt", "text": "Padrão de email: assunto e saudação."}]}
                status, data = self.request("POST", f"/api/conversations/{conversation}/turn", body, self.headers)
                self.assertEqual(status, 200, data)
                self.assertEqual(data["assistant_message"]["metadata"]["sources"][0]["document"], "exemplo.txt")

    def test_unconfigured_openrouter_is_not_used_for_chatgpt_embeddings(self):
        from nexus.ai.openrouter import OpenRouterProvider
        from nexus.ai.retrieval import LexicalIndex
        from nexus.conversation.attachments import TemporaryAttachmentIndex

        unconfigured = OpenRouterProvider(api_key="synthetic")
        server = StudioServer(0, ai_provider=unconfigured, ai_provider_name="openrouter")
        try:
            self.assertIsNone(server.ai_embedding_provider)
            server.ai_provider_name = "chatgpt"
            with patch.object(server, "ai_ready", return_value=True):
                base = server.semantic_index()
                self.assertIsInstance(base, LexicalIndex)
                attachment = TemporaryAttachmentIndex(base, unconfigured,
                    [{"name": "email.txt", "text": "O email contém uma saudação."}], lexical=True)
                self.assertTrue(attachment.search("email saudação", unconfigured, strategy="lexical"))
        finally:
            server.server_close()

    def test_turn_history_persists_and_corpus_change_discards_old_assistant_context(self):
        self.assertEqual(self.request("GET", "/api/conversations")[0], 403)
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        answer = AgentResult("Olá, teste.", (), (), (), (), "conversation")
        with patch("nexus.conversation.agent.run_turn", return_value=answer) as run:
            path = f"/api/conversations/{conversation}/turn"
            self.assertEqual(self.request("POST", path, {"message": "Primeira"}, self.headers)[0], 200)
            self.assertEqual(self.request("POST", path, {"message": "Segunda"}, self.headers)[0], 200)
            self.assertEqual(run.call_args.args[3], [{"role": "user", "content": "Primeira"},
                                                     {"role": "assistant", "content": "Olá, teste."}])
            self.request("POST", "/api/demo", {}, self.headers)
            self.assertEqual(self.request("POST", path, {"message": "Terceira"}, self.headers)[0], 200)
            self.assertTrue(all(item["role"] == "user" for item in run.call_args.args[3]))
            visible = self.request("GET", f"/api/conversations/{conversation}", headers=self.headers)[1]
            self.assertTrue(visible["messages"][1]["metadata"]["stale"])
            self.assertNotIn("Olá, teste.", visible["messages"][1]["content"])
            self.assertEqual(visible["messages"][5]["content"], "Olá, teste.")
            # Replacing with the same corpus preserves the current response,
            # but does not revive answers from an earlier generation.
            self.request("POST", "/api/demo", {}, self.headers)
            self.assertEqual(self.request("POST", path, {"message": "Quarta"}, self.headers)[0], 200)
            self.assertEqual(run.call_args.args[3][-1], {"role": "assistant", "content": "Olá, teste."})
        self.stop_server()
        self.start_server()
        status, stored = self.request("GET", f"/api/conversations/{conversation}", headers=self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(len(stored["messages"]), 8)
        self.assertEqual(stored["title"], "Primeira")

    def test_sources_and_current_history_survive_restart_and_failed_import(self):
        self.assertEqual(self.request("POST", "/api/documents", {"name": "regra.txt", "text": "acesso requer aprovação."}, self.headers)[0], 200)
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        path = f"/api/conversations/{conversation}"
        answer = AgentResult("Resposta preservada.", (), (), (), (), "conversation")
        with patch("nexus.conversation.agent.run_turn", return_value=answer) as run:
            self.assertEqual(self.request("POST", path + "/turn", {"message": "Como?"}, self.headers)[0], 200)
            self.assertEqual(self.request("POST", "/api/documents", {"name": "inválido.txt", "text": ""}, self.headers)[0], 400)
            self.assertEqual(self.request("GET", path, headers=self.headers)[1]["messages"][1]["content"], "Resposta preservada.")
            self.stop_server()
            self.start_server()
            self.assertEqual(self.request("GET", "/api/session")[1]["documents"][0]["name"], "regra.txt")
            self.assertEqual(self.request("GET", path, headers=self.headers)[1]["messages"][1]["content"], "Resposta preservada.")
            self.assertEqual(self.request("POST", path + "/turn", {"message": "Continue"}, self.headers)[0], 200)
            self.assertEqual(run.call_args.args[3][-1]["content"], "Resposta preservada.")
            self.assertEqual(self.request("POST", "/api/documents", {"name": "nova.txt", "text": "outra regra"}, self.headers)[0], 200)
            self.assertTrue(self.request("GET", path, headers=self.headers)[1]["messages"][1]["metadata"]["stale"])

    def test_corpus_write_failure_rolls_back_documents_and_generation(self):
        self.assertEqual(self.request("POST", "/api/demo", {}, self.headers)[0], 200)
        original = self.request("GET", "/api/session")[1]["documents"]
        stamp = self.server.workspace_versions.current("local", "local")
        with patch.object(self.server.corpus_store, "_advance", side_effect=ValueError("failure")):
            self.assertEqual(self.request("POST", "/api/documents", {"name": "a.txt", "text": "nova fonte"}, self.headers)[0], 400)
        self.assertEqual(self.request("GET", "/api/session")[1]["documents"], original)
        self.assertEqual(self.server.workspace_versions.current("local", "local"), stamp)
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("GET", "/api/session")[1]["documents"], original)

    def test_remove_source_is_persisted_invalidates_history_and_rejects_stale_list(self):
        self.request("POST", "/api/documents", {"name": "repetido.txt", "text": "alfa requer licença."}, self.headers)
        self.request("POST", "/api/documents", {"name": "repetido.txt", "text": "beta requer registro."}, self.headers)
        before = self.request("GET", "/api/session")[1]
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        path = f"/api/conversations/{conversation}"
        with patch("nexus.conversation.agent.run_turn", return_value=AgentResult("Resposta antiga", (), (), (), (), "conversation")):
            self.assertEqual(self.request("POST", path + "/turn", {"message": "Como?"}, self.headers)[0], 200)
        self.server.ai_index = object()
        body = {"revision_id": before["documents"][0]["revision_id"], "corpus_fingerprint": before["corpus_fingerprint"]}
        self.assertEqual(self.request("POST", "/api/documents/remove", body, self.headers | {"Origin": "http://evil.example"})[0], 403)
        status, result = self.request("POST", "/api/documents/remove", body, self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(len(result["documents"]), 1)
        self.assertIsNone(self.server.ai_index)
        self.assertTrue(self.request("GET", path, headers=self.headers)[1]["messages"][1]["metadata"]["stale"])
        self.assertEqual(self.request("POST", "/api/documents/remove", body, self.headers)[0], 400)
        self.assertEqual(self.request("POST", "/api/search", {"query": "alfa"}, self.headers)[1]["results"], [])
        self.assertEqual(len(self.request("POST", "/api/search", {"query": "beta"}, self.headers)[1]["results"]), 1)
        self.stop_server(); self.start_server()
        session = self.request("GET", "/api/session")[1]
        self.assertEqual(len(session["documents"]), 1)
        self.assertEqual(self.request("POST", "/api/search", {"query": "beta"}, self.headers)[1]["results"][0]["document"], "repetido.txt")

    def test_failed_removal_does_not_change_corpus(self):
        self.request("POST", "/api/demo", {}, self.headers)
        before = self.request("GET", "/api/session")[1]
        body = {"revision_id": before["documents"][0]["revision_id"], "corpus_fingerprint": before["corpus_fingerprint"]}
        stamp = self.server.workspace_versions.current("local", "local")
        with patch.object(self.server.corpus_store, "_advance", side_effect=ValueError("failure")):
            self.assertEqual(self.request("POST", "/api/documents/remove", body, self.headers)[0], 400)
        self.assertEqual(self.request("GET", "/api/session")[1]["documents"], before["documents"])
        self.assertEqual(self.server.workspace_versions.current("local", "local"), stamp)
        self.stop_server()
        self.start_server()
        self.assertEqual(self.request("GET", "/api/session")[1]["documents"], before["documents"])

    def test_failed_model_does_not_save_partial_turn(self):
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        with patch("nexus.conversation.agent.run_turn", side_effect=RuntimeError("secret")):
            status, data = self.request("POST", f"/api/conversations/{conversation}/turn", {"message": "Oi"}, self.headers)
        self.assertEqual(status, 503)
        self.assertNotIn("secret", str(data))
        self.assertEqual(self.request("GET", f"/api/conversations/{conversation}", headers=self.headers)[1]["messages"], [])

    def test_branch_endpoint_preserves_original(self):
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        result = AgentResult("Resposta original", (), (), (), (), "conversation")
        with patch("nexus.conversation.agent.run_turn", return_value=result):
            turn = self.request("POST", f"/api/conversations/{conversation}/turn", {"message": "Pergunta"}, self.headers)[1]
        status, branch = self.request("POST", f"/api/conversations/{conversation}/branch",
                                      {"message_id": turn["assistant_message"]["id"], "mode": "regenerate"}, self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(branch["message"], "Pergunta")
        self.assertEqual(self.request("GET", f"/api/conversations/{branch['id']}", headers=self.headers)[1]["messages"], [])
        self.assertEqual(len(self.request("GET", f"/api/conversations/{conversation}", headers=self.headers)[1]["messages"]), 2)

    def test_stream_forwards_runtime_events_and_saves_completed_turn(self):
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        result = AgentResult("Olá!", (), (), (), (), "conversation")
        def fake_stream(provider, index, message, history, cancel):
            yield {"type": "answer_delta", "text": "Olá"}
            yield {"type": "answer_delta", "text": "!"}
            yield {"type": "completed", "result": result}
        with patch("nexus.conversation.agent.stream_turn", side_effect=fake_stream):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps({"message": "Oi"}), self.headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
            conn.close()
        self.assertEqual([event["type"] for event in events], ["answer_delta", "answer_delta", "completed"])
        self.assertEqual(events[-1]["assistant_message"]["content"], "Olá!")
        stored = self.request("GET", f"/api/conversations/{conversation}", headers=self.headers)[1]
        self.assertEqual(len(stored["messages"]), 2)

    def test_stream_and_history_resolve_only_sources_reported_by_each_activity(self):
        self.request("POST", "/api/documents", {"name": "politica.txt", "text": "Acesso requer aprovação."}, self.headers)
        revision = self.server.lab._documents[0].parsed.revision_id
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        activity = Activity("lexical_search", "acesso", 2, (revision, "unknown-revision"))
        result = AgentResult("Resposta sintética.", (), (), (activity,), (), "conversation")
        def fake_stream(provider, index, message, history, cancel):
            yield {"type": "activity_started", "tool": "lexical_search", "query": "acesso"}
            yield {"type": "activity_completed", "tool": "lexical_search", "query": "acesso", "results": 2,
                   "source_revision_ids": (revision, "unknown-revision")}
            yield {"type": "completed", "result": result}
        with patch("nexus.conversation.agent.stream_turn", side_effect=fake_stream):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps({"message": "acesso"}), self.headers)
            response = conn.getresponse()
            events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
            conn.close()
        completed_activity = events[1]
        self.assertEqual(completed_activity["source_names"], ["politica.txt"])
        self.assertTrue(completed_activity["sources_unresolved"])
        self.assertNotIn("source_revision_ids", completed_activity)
        stored = self.request("GET", f"/api/conversations/{conversation}", headers=self.headers)[1]
        recorded = stored["messages"][1]["metadata"]["activities"][0]
        self.assertEqual(recorded["source_names"], ["politica.txt"])
        self.assertTrue(recorded["sources_unresolved"])
        self.assertNotIn("source_revision_ids", recorded)

    def test_disconnect_sets_cancellation_and_does_not_save_turn(self):
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        observed = threading.Event()
        def fake_stream(provider, index, message, history, cancel):
            yield {"type": "activity_started", "tool": "hybrid_search", "query": "teste"}
            if cancel.wait(5):
                observed.set()
        with patch("nexus.conversation.agent.stream_turn", side_effect=fake_stream):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps({"message": "Oi"}), self.headers)
            response = conn.getresponse()
            self.assertTrue(response.readline().startswith(b"data: "))
            response.close()
            conn.close()
            self.assertTrue(observed.wait(5))
        stored = self.request("GET", f"/api/conversations/{conversation}", headers=self.headers)[1]
        self.assertEqual(stored["messages"], [])

    def test_invalid_attachments_are_rejected_before_provider_call(self):
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        status, data = self.request("POST", f"/api/conversations/{conversation}/stream",
                                    {"message": "Oi", "attachments": "invalid"}, self.headers)
        self.assertEqual(status, 400, data)
        self.assertEqual(self.request("GET", f"/api/conversations/{conversation}", headers=self.headers)[1]["messages"], [])

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_real_graph_two_turns_and_persistent_http_history_with_fake_provider(self):
        class FakeProvider:
            embedding_model = "fake-embedding"
            def __init__(self):
                self.calls = []
            def embed(self, texts):
                return [[1.0, 0.5] for _ in texts]
            def chat(self, messages, *, json_schema=None):
                self.calls.append(messages)
                if "route" in json_schema["properties"]:
                    return '{"route":"search","query":"conta corporativa aprovação"}'
                return '{"claims":[{"text":"Há uma aprovação candidata.","sources":[0]}],"gaps":[]}'
        provider = FakeProvider()
        self.server.ai_provider = provider
        self.request("POST", "/api/demo", {}, self.headers)
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        route = f"/api/conversations/{conversation}/turn"
        self.assertEqual(self.request("POST", route, {"message": "Como criar conta?"}, self.headers)[0], 200)
        status, data = self.request("POST", route, {"message": "E a aprovação?"}, self.headers)
        self.assertEqual(status, 200, data)
        sent = json.loads(provider.calls[2][1]["content"])
        self.assertEqual(len(sent["history"]), 2)
        self.assertTrue(data["assistant_message"]["metadata"]["sources"])

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_real_graph_stream_emits_model_chunks_and_real_search_activity(self):
        class FakeProvider:
            embedding_model = "fake-embedding"
            def embed(self, texts):
                return [[1.0, 0.5] for _ in texts]
            def chat(self, messages, *, json_schema=None):
                if "route" in json_schema["properties"]:
                    content = json.loads(messages[1]["content"])
                    if content["message"] == "Oi":
                        return '{"route":"direct","query":""}'
                    return '{"route":"search","query":"conta corporativa aprovação"}'
                return '{"claims":[{"text":"Há aprovação candidata.","sources":[0]}],"gaps":[]}'
            def stream_chat(self, messages, *, cancel):
                yield "Olá"
                yield "!"
        self.server.ai_provider = FakeProvider()
        self.server.checkpoint_db = Path(self.temp.name) / "checkpoints.sqlite3"
        self.request("POST", "/api/demo", {}, self.headers)
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        def stream(message):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps({"message": message}), self.headers)
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
            conn.close()
            return events
        first = stream("Oi")
        self.assertEqual([e["type"] for e in first], ["answer_delta", "answer_delta", "completed"])
        self.assertEqual(first[-1]["assistant_message"]["content"], "Olá!")
        second = stream("E a conta?")
        self.assertEqual([e["type"] for e in second], ["activity_started", "activity_completed", "completed"])
        self.assertTrue(second[-1]["assistant_message"]["metadata"]["sources"])
        from nexus.conversation.checkpoint import LocalCheckpointer, checkpoint_thread_id
        stamp = self.server.workspace_versions.current("local", "local")
        thread = checkpoint_thread_id("local", "local", conversation, stamp)
        other = LocalCheckpointer(self.server.checkpoint_db)
        checkpoint = other.saver.get({"configurable": {"thread_id": thread}})
        self.assertIsNotNone(checkpoint)
        self.assertEqual(checkpoint["channel_values"]["message"], "E a conta?")
        other.close()
        self.assertEqual(self.request("POST", "/api/documents", {"name": "nova.txt", "text": "Fonte sintética adicional."}, self.headers)[0], 200)
        self.assertEqual(stream("E a conta?")[-1]["type"], "completed")
        next_stamp = self.server.workspace_versions.current("local", "local")
        next_thread = checkpoint_thread_id("local", "local", conversation, next_stamp)
        self.assertNotEqual(thread, next_thread)
        self.assertEqual(self.request("POST", f"/api/conversations/{conversation}/delete", {}, self.headers)[0], 200)
        other = LocalCheckpointer(self.server.checkpoint_db)
        self.assertIsNone(other.saver.get({"configurable": {"thread_id": thread}}))
        self.assertIsNone(other.saver.get({"configurable": {"thread_id": next_thread}}))
        other.close()

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_turn_attachment_is_retrieved_and_does_not_modify_workspace(self):
        class FakeProvider:
            embedding_model = "fake-embedding"
            def embed(self, texts):
                return [[1.0, 0.5] for _ in texts]
            def chat(self, messages, *, json_schema=None):
                if "route" in json_schema["properties"]:
                    return '{"route":"direct","query":""}'
                return '{"claims":[{"text":"O arquivo exige revisão.","sources":[0]}],"gaps":[]}'
            def stream_chat(self, messages, *, cancel):
                yield "Olá"
        self.server.ai_provider = FakeProvider()
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        body = {"message": "O que diz o arquivo?", "attachments": [{"name": "teste.txt", "text": "Solicitação requer revisão."}]}
        conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps(body), self.headers)
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
        conn.close()
        self.assertEqual([event["type"] for event in events], ["activity_started", "activity_completed", "completed"])
        metadata = events[-1]["assistant_message"]["metadata"]
        self.assertTrue(metadata["temporary_attachments"])
        self.assertEqual(metadata["sources"][0]["document"], "teste.txt")
        self.assertEqual(metadata["sources"][0]["scope"], "turn")
        self.assertEqual(self.server.lab.documents(), [])

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_attachment_forces_search_without_workspace_atlas_expansion(self):
        class FakeProvider:
            embedding_model = "synthetic"
            def embed(self, texts):
                return [[1.0, 0.5] for _ in texts]
            def chat(self, messages, *, json_schema=None):
                if "route" in json_schema["properties"]:
                    return '{"route":"requirements","query":"liberação"}'
                return '{"claims":[{"text":"Há fonte recuperada.","sources":[0]}],"gaps":[]}'
            def stream_chat(self, messages, *, cancel):
                raise AssertionError("not used")
        self.server.ai_provider = FakeProvider()
        self.server.lab.add("workspace.txt", "liberação requer registro.")
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        body = {"message": "Quais os requisitos?", "attachments": [{"name": "temporario.txt", "text": "liberação requer teste."}]}
        conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps(body), self.headers)
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
        conn.close()
        metadata = events[-1]["assistant_message"]["metadata"]
        self.assertTrue(metadata["temporary_attachments"])
        self.assertEqual([activity["tool"] for activity in metadata["activities"]], ["hybrid_search"])
        self.assertTrue(any(source.get("scope") == "turn" for source in metadata["sources"]))
        self.assertEqual([doc["name"] for doc in self.server.lab.documents()], ["workspace.txt"])
        self.assertEqual(metadata["visuals"], [])

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_agent_invokes_real_candidate_requirement_tool_and_records_evidence(self):
        class FakeProvider:
            embedding_model = "fake-embedding"
            def embed(self, texts):
                return [[1.0, 0.5] for _ in texts]
            def chat(self, messages, *, json_schema=None):
                if "route" in json_schema["properties"]:
                    return '{"route":"requirements","query":"liberação"}'
                return '{"claims":[{"text":"Há requisito candidato de registro.","sources":[0]}],"gaps":[]}'
            def stream_chat(self, messages, *, cancel):
                yield "não usado"
        self.server.ai_provider = FakeProvider()
        self.server.checkpoint_db = Path(self.temp.name) / "checkpoints.sqlite3"
        self.server.lab.add("a.txt", "liberação requer registro.")
        self.server.lab.add("b.txt", "registro requer validação.")
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps({"message": "Quais os requisitos?"}), self.headers)
        response = conn.getresponse()
        events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
        conn.close()
        self.assertEqual([event["type"] for event in events], ["activity_started", "activity_completed",
                                                                "activity_started", "activity_completed", "completed"])
        metadata = events[-1]["assistant_message"]["metadata"]
        self.assertEqual([activity["tool"] for activity in metadata["activities"]],
                         ["hybrid_search", "bm25", "lexical_seed_search", "candidate_requirements",
                          "conditional_extraction", "literal_conflict_scan"])
        self.assertEqual(metadata["sources"][0]["text"], "liberação requer registro.")
        self.assertEqual(metadata["sources"][0]["document"], "a.txt")
        self.assertTrue(any("não validados" in gap for gap in metadata["gaps"]))
        visual = metadata["visuals"][0]
        self.assertEqual(visual["type"], "candidate_dependencies")
        self.assertEqual(visual["edges"][0]["evidence_id"], metadata["sources"][0]["evidence"]["evidence_id"])

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_stream_procedural_conflict_preserves_both_sources_and_trace(self):
        class FakeProvider:
            embedding_model = "synthetic"
            def embed(self, texts):
                return [[1.0, 0.5] for _ in texts]
            def chat(self, messages, *, json_schema=None):
                if "route" in json_schema["properties"]:
                    return '{"route":"requirements","query":"Acesso"}'
                return '{"claims":[{"text":"As fontes divergem sobre aprovação.","sources":[0,1]}],"gaps":[]}'
            def stream_chat(self, messages, *, cancel):
                raise AssertionError("grounded answers are validated before publication")
        self.server.ai_provider = FakeProvider()
        self.server.lab.add("afirmativa.txt", "Acesso requer aprovação.")
        self.server.lab.add("negativa.txt", "Acesso não requer aprovação.")
        self.server.lab.add("condicao.txt", "Se aprovado, Acesso requer registro.")
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps({"message": "Quais requisitos de Acesso?"}), self.headers)
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
        conn.close()
        self.assertEqual(events[-1]["type"], "completed")
        metadata = events[-1]["assistant_message"]["metadata"]
        self.assertEqual({source["document"] for source in metadata["sources"][:2]}, {"afirmativa.txt", "negativa.txt"})
        self.assertEqual(len(metadata["claims"][0]["evidence"]), 2)
        self.assertTrue(any("Possível conflito literal" in gap for gap in metadata["gaps"]))
        self.assertIn("literal_conflict_scan", [activity["tool"] for activity in metadata["activities"]])
        self.assertIn("conditional_extraction", [activity["tool"] for activity in metadata["activities"]])

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_semantic_seed_expands_to_requirement_beyond_initial_top_k(self):
        class FakeSemanticProvider:
            embedding_model = "test-double"
            def embed(self, texts):
                vectors = []
                for text in texts:
                    if "liberação" in text or "finalizar operação" in text:
                        vectors.append([1.0, 0.0])
                    elif "validação" in text:
                        vectors.append([0.0, 1.0])
                    else:
                        vectors.append([0.5, 0.5])
                return vectors
            def chat(self, messages, *, json_schema=None):
                if "route" in json_schema["properties"]:
                    return '{"route":"requirements","query":"finalizar operação"}'
                return '{"claims":[{"text":"Há uma dependência candidata.","sources":[1]}],"gaps":[]}'
            def stream_chat(self, messages, *, cancel):
                yield "não usado"
        self.server.ai_provider = FakeSemanticProvider()
        self.server.lab.add("acao.txt", "liberação requer registro.")
        self.server.lab.add("dependencia.txt", "registro requer validação.")
        for i in range(5):
            self.server.lab.add(f"distrator{i}.txt", f"Outro conteúdo {i}.")
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps({"message": "O que requer finalizar operação?"}), self.headers)
        response = conn.getresponse()
        events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
        conn.close()
        self.assertEqual(events[-1]["type"], "completed", events)
        metadata = events[-1]["assistant_message"]["metadata"]
        dependent = next(item for item in metadata["sources"] if item.get("document") == "dependencia.txt")
        self.assertEqual(dependent["hops_from_seed"], 1)
        self.assertEqual(dependent["text"], "registro requer validação.")

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph")
    def test_long_conversation_uses_persisted_versioned_summary(self):
        class FakeProvider:
            def __init__(self):
                self.calls = []
            def chat(self, messages, *, json_schema=None):
                self.calls.append((messages, json_schema))
                if "summary" in json_schema["properties"]:
                    return '{"summary":"O usuário apresentou onze perguntas."}'
                return '{"route":"direct","query":""}'
            def stream_chat(self, messages, *, cancel):
                yield "Continuamos."
        provider = FakeProvider()
        self.server.ai_provider = provider
        conversation = self.request("POST", "/api/conversations", {}, self.headers)[1]["id"]
        store = self.server.conversation_store()
        stamp = self.server.workspace_versions.current("local", "local")
        meta = {"workspace_version": stamp, "corpus_fingerprint": self.server.corpus_fingerprint()}
        for i in range(11):
            store.append_turn("local", "local", conversation, f"Pergunta {i}", f"Resposta {i}", metadata=meta)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", f"/api/conversations/{conversation}/stream", json.dumps({"message": "Continue"}), self.headers)
        response = conn.getresponse()
        events = [json.loads(part[6:]) for part in response.read().decode().split("\n\n") if part.startswith("data: ")]
        conn.close()
        self.assertEqual(events[-1]["type"], "completed")
        self.assertEqual(len(provider.calls), 2)
        planner_input = json.loads(provider.calls[1][0][1]["content"])
        self.assertEqual(planner_input["memory_summary"], "O usuário apresentou onze perguntas.")
        self.assertLessEqual(len(planner_input["history"]), 20)
        self.assertIsNotNone(store.get_summary("local", "local", conversation))


if __name__ == "__main__":
    unittest.main()
