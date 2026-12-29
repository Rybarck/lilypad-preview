import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest

from nexus.studio.server import StudioServer


class Provider:
    chat_model = "test-chat"
    embedding_model = "test-embedding"
    def chat(self, messages, **kwargs): return "test"
    def embed(self, texts): return [[1.0, 0.0] for _ in texts]


class BackgroundIndexTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.path = Path(self.tmp.name) / "studio.sqlite"
        self.server = StudioServer(0, ai_provider=Provider(), conversation_db=self.path, knowledge_linking=True)
        self.started, self.release = threading.Event(), threading.Event()
        self.should_fail = False
        self.server._build_knowledge = self.build
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.server._index_queue.join()
        self.tmp.cleanup()

    def build(self, lab, previous, config, chat, embedding, *, progress, cancel, checkpoint):
        self.job_cancel = cancel
        if lab._documents:
            progress("document", lab._documents[-1].name, 1, 1)
        self.worker_chat = chat
        self.started.set()
        if not self.release.wait(30):
            raise RuntimeError("test timeout")
        checkpoint()
        if self.should_fail:
            raise RuntimeError("synthetic failure")
        root = self.server._index_root()
        root.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix="nexus-index-", dir=root))
        return {"directory": stage.name, "config": config,
                "graph": {"documents": {d.node_id: d.parsed.content_sha256 for d in lab._documents},
                          "nodes": [], "edges": []}}, None

    def request(self, method, route, body=None, project="local"):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=15)
        headers = {"Origin": f"http://127.0.0.1:{self.server.server_port}",
                   "X-Nexus-Token": self.server.token, "X-Nexus-Project": project,
                   "Content-Type": "application/json"}
        connection.request(method, route, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        payload = json.loads(response.read())
        connection.close()
        return response.status, payload

    def wait_for(self, state, project="local"):
        end = time.monotonic() + 5
        while time.monotonic() < end:
            status, payload = self.request("GET", "/api/index/status", project=project)
            if status == 200 and payload["state"] == state:
                return payload
            time.sleep(.02)
        self.fail(f"index state did not become {state}")

    def start_index(self):
        code, result = self.request("POST", "/api/index/start", {})
        self.assertEqual(code, 200, result)
        self.assertTrue(self.started.wait(2))

    def test_manual_pause_resume_preserves_work(self):
        self.request("POST", "/api/documents", {"name": "a.md", "text": "first source"})
        self.assertEqual(self.request("GET", "/api/session")[1]["indexing"]["state"], "waiting")
        self.assertEqual(self.request("POST", "/api/atlas", {})[1]["indexing"]["state"], "waiting")
        self.assertFalse(self.started.is_set())
        self.start_index()
        job = self.job_cancel
        self.assertEqual(self.request("POST", "/api/index/pause", {})[1]["indexing"]["state"], "paused")
        self.release.set()
        self.assertEqual(self.request("POST", "/api/index/start", {})[0], 400)
        self.assertEqual(self.request("GET", "/api/index/status")[1]["document"], "a.md")
        self.assertIsNone(self.server.knowledge_graph())
        self.assertEqual(self.request("POST", "/api/index/resume", {})[0], 200)
        self.wait_for("ready")
        self.assertIs(self.job_cancel, job)
        self.assertFalse(job.is_set())

    def test_indexing_does_not_block_navigation_and_serializes_multiple_uploads(self):
        status, first = self.request("POST", "/api/documents", {"name": "a.md", "text": "first source"})
        self.assertEqual(status, 200)
        self.start_index()
        self.assertEqual(self.request("GET", "/api/session")[0], 200)
        self.assertEqual(self.request("POST", "/api/atlas", {})[0], 200)
        self.assertEqual(self.request("GET", "/api/conversations")[0], 200)
        conversation = self.request("POST", "/api/conversations", {})[1]["id"]
        code, response = self.request("POST", f"/api/conversations/{conversation}/turn", {"message": "O que há nas fontes?"})
        self.assertEqual(code, 200, response)
        doc = self.request("GET", "/api/session")[1]["documents"][0]
        self.assertEqual(self.request("POST", "/api/documents/view", {"revision_id": doc["revision_id"]})[1]["text"], "first source")
        search = self.request("POST", "/api/ai/search", {"query": "first"})[1]
        self.assertEqual(search["strategy"], "lexical")
        self.assertEqual(search["results"][0]["document"], "a.md")
        status, second = self.request("POST", "/api/documents", {"name": "b.md", "text": "second source"})
        self.assertEqual(status, 200)
        self.assertEqual(second["indexing"]["state"], "waiting")
        self.assertTrue(self.job_cancel.is_set())
        self.assertEqual(len(self.server.corpus_store.pending("local")._documents), 2)
        self.start_index()
        self.release.set()
        self.wait_for("ready")
        self.assertNotIn("document", self.server.index_status())
        self.assertEqual([d["name"] for d in self.server.lab.documents()], ["a.md", "b.md"])
        self.assertIsNone(self.server.corpus_store.pending("local"))
        self.assertEqual(len(self.server.knowledge_graph()["documents"]), 2)

    def test_removal_during_build_never_restores_the_old_source(self):
        self.request("POST", "/api/documents", {"name": "old.md", "text": "obsolete"})
        self.start_index()
        session = self.request("GET", "/api/session")[1]
        revision = session["documents"][0]["revision_id"]
        code, result = self.request("POST", "/api/documents/remove", {
            "revision_id": revision, "corpus_fingerprint": session["corpus_fingerprint"]})
        self.assertEqual(code, 200, result)
        self.assertEqual(result["documents"], [])
        self.assertEqual(self.request("POST", "/api/documents/view", {"revision_id": revision})[0], 400)
        self.assertEqual(self.request("POST", "/api/ai/search", {"query": "obsolete"})[1]["results"], [])
        self.assertTrue(self.job_cancel.is_set())
        self.assertEqual(result["indexing"]["state"], "idle")
        self.assertIsNone(self.server.corpus_store.pending("local"))
        self.release.set()
        self.server._index_queue.join()
        self.assertEqual(self.server.corpus_store.load().documents(), [])
        self.assertIsNone(self.server.knowledge_graph())
        self.assertIsNone(self.server.corpus_store.knowledge("local"))
        self.assertEqual(self.server.index_status()["state"], "idle")

    def test_clear_invalidates_multiple_jobs_before_new_upload(self):
        from nexus.local_lab import LocalLab
        self.request("POST", "/api/documents", {"name": "a.md", "text": "first"})
        self.start_index()
        self.request("POST", "/api/documents", {"name": "b.md", "text": "second"})
        self.server.enqueue_corpus(LocalLab())
        self.assertTrue(self.job_cancel.is_set())
        self.assertEqual(self.server.index_status()["queued"], 0)
        self.request("POST", "/api/documents", {"name": "new.md", "text": "current"})
        self.start_index()
        self.release.set()
        self.wait_for("ready")
        self.assertEqual([doc["name"] for doc in self.server.corpus_store.load().documents()], ["new.md"])
        self.assertEqual(len(self.server.knowledge_graph()["documents"]), 1)

    def test_empty_legacy_pending_is_retired_without_model(self):
        self.server.ai_provider = None
        self.server.corpus_store.save_pending(self.server.lab, "local")
        self.assertEqual(self.request("GET", "/api/session")[1]["indexing"]["state"], "idle")
        self.assertIsNone(self.server.corpus_store.pending("local"))
        self.assertFalse(self.started.is_set())

    def test_codex_controls_use_interactive_session_during_build(self):
        from nexus.ai.codex_legacy import CodexLegacyProvider
        session = self.server.codex_legacy
        session.status = lambda: {"connected": True}
        session.models = lambda: [{"id": "test-model"}]
        session.disconnect = lambda: None
        self.server.ai_provider = CodexLegacyProvider(session, "test-model")
        self.server.ai_provider_name = "codex_legacy"
        self.request("POST", "/api/documents", {"name": "a.md", "text": "source"})
        self.start_index()
        self.assertIsNot(self.worker_chat.session, session)
        self.assertEqual(self.request("POST", "/api/codex-legacy/status", {})[0], 200)
        self.assertEqual(self.request("POST", "/api/codex-legacy/models", {})[0], 200)
        self.assertEqual(self.request("POST", "/api/codex-legacy/disconnect", {})[0], 200)
        self.assertTrue(self.worker_chat.lifetime.is_set())
        self.release.set()
        self.server._index_queue.join()
        self.assertIsNone(self.server.knowledge_graph())

    def test_upload_without_provider_is_readable_before_connection(self):
        self.server.ai_provider = None
        code, result = self.request("POST", "/api/documents", {"name": "offline.md", "text": "offline"})
        self.assertEqual(code, 200, result)
        self.assertEqual(result["indexing"]["state"], "waiting")
        self.assertEqual(self.server.corpus_store.load().documents()[0]["name"], "offline.md")
        self.assertFalse(self.started.is_set())

    def test_existing_corpus_waits_for_manual_start(self):
        from nexus.local_lab import LocalLab
        self.server.knowledge_linking = False
        lab = LocalLab()
        lab.add("existing.md", "already saved")
        self.server.replace_corpus(lab)
        self.server.knowledge_linking = True
        status, session = self.request("GET", "/api/session")
        self.assertEqual(status, 200)
        self.assertEqual([doc["name"] for doc in session["documents"]], ["existing.md"])
        self.start_index()
        self.assertEqual(self.request("GET", "/api/session")[0], 200)
        atlas = self.request("POST", "/api/atlas", {})[1]
        self.assertEqual(atlas["indexing"]["state"], "indexing")
        self.release.set()
        self.wait_for("ready")
        self.assertEqual(len(self.server.knowledge_graph()["documents"]), 1)

    def test_failure_keeps_pending_sources_and_retry_publishes_them(self):
        self.should_fail = True
        self.assertEqual(self.request("POST", "/api/documents", {"name": "a.md", "text": "source"})[0], 200)
        self.start_index()
        self.release.set()
        self.wait_for("error")
        self.assertEqual(self.server.lab.documents()[0]["name"], "a.md")
        self.assertEqual(len(self.server.corpus_store.pending("local")._documents), 1)
        self.should_fail = False
        self.assertEqual(self.request("POST", "/api/index/retry", {})[0], 200)
        self.wait_for("ready")
        self.assertEqual(len(self.server.lab.documents()), 1)
        self.assertIsNone(self.server.corpus_store.pending("local"))

    def test_project_switch_does_not_publish_into_other_project(self):
        project = self.request("POST", "/api/projects", {"name": "Other"})[1]["id"]
        self.request("POST", "/api/documents", {"name": "a.md", "text": "source"})
        self.start_index()
        self.assertEqual(self.request("GET", "/api/session", project=project)[1]["documents"], [])
        self.release.set()
        self.wait_for("ready", project="local")
        self.assertEqual(self.request("GET", "/api/session", project=project)[1]["documents"], [])
        self.assertEqual(len(self.request("GET", "/api/session", project="local")[1]["documents"]), 1)

    def test_pending_sources_wait_after_restart(self):
        self.assertEqual(self.request("POST", "/api/documents", {"name": "a.md", "text": "source"})[0], 200)
        self.start_index()
        self.server.shutdown()
        self.server.server_close()
        self.release.set()
        self.thread.join()
        self.server._index_queue.join()
        self.server = StudioServer(0, ai_provider=Provider(), conversation_db=self.path, knowledge_linking=True)
        self.server._build_knowledge = self.build
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.assertEqual(self.request("GET", "/api/session")[1]["indexing"]["state"], "waiting")
        self.start_index()
        self.wait_for("ready")
        self.assertEqual([doc["name"] for doc in self.server.lab.documents()], ["a.md"])
        self.assertIsNone(self.server.corpus_store.pending("local"))
