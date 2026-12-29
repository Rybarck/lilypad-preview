import unittest
from pathlib import Path
from queue import Queue
from unittest.mock import patch
from tempfile import TemporaryDirectory

from nexus.ai.codex_legacy import CodexLegacyError, CodexLegacySession, CodexLegacyProvider, find_codex


class CodexLegacyTests(unittest.TestCase):
    def test_windows_desktop_install_is_discovered_without_path(self):
        import os
        if os.name != "nt":
            self.skipTest("Windows desktop installation")
        with TemporaryDirectory() as directory:
            binary = Path(directory) / "OpenAI" / "Codex" / "bin" / "bundle" / "codex.exe"
            binary.parent.mkdir(parents=True)
            binary.touch()
            with patch.dict("os.environ", {"LOCALAPPDATA": directory}, clear=True), patch("shutil.which", return_value=None):
                self.assertEqual(find_codex(), str(binary))

    def test_explicit_executable_must_be_absolute_and_exist(self):
        with patch.dict("os.environ", {"NEXUS_CODEX_EXECUTABLE": "relative-codex"}):
            self.assertIsNone(find_codex())

    def make_session(self, responses):
        session = CodexLegacySession(Path("unused"), executable="codex")
        session._start = lambda: None
        calls = []
        def rpc(method, params=None):
            calls.append((method, params))
            return responses[method]
        session._rpc = rpc
        return session, calls

    def test_managed_login_uses_codex_browser_and_checks_origin(self):
        session, calls = self.make_session({"account/login/start": {
            "authUrl": "https://auth.openai.com/authorize?state=example", "loginId": "attempt"}})
        self.assertTrue(session.connect()["authorization_url"].startswith("https://auth.openai.com/"))
        self.assertEqual(calls, [("account/login/start", {"type": "chatgpt"})])
        with self.assertRaises(CodexLegacyError):
            session.connect()
        bad, _ = self.make_session({"account/login/start": {"authUrl": "https://example.com/", "loginId": "x"}})
        with self.assertRaises(CodexLegacyError):
            bad.connect()

    def test_status_and_disconnect_do_not_expose_credentials(self):
        session, calls = self.make_session({"account/read": {"account": {"type": "chatgpt", "planType": "free", "email": "secret@example.com"}},
                                            "account/logout": {}})
        self.assertEqual(session.status(), {"connected": True, "plan": "free", "login_state": "connected"})
        session.disconnect()
        self.assertEqual(calls[-1][0], "account/logout")

    def test_catalog_rejects_truncation_and_filters_hidden(self):
        session, _ = self.make_session({"model/list": {"data": [{"model": "m", "displayName": "Model"},
                                                                   {"model": "hidden", "displayName": "Hidden", "hidden": True}],
                                                        "nextCursor": None}})
        self.assertEqual(session.models(), [{"id": "m", "name": "Model"}])
        session, _ = self.make_session({"model/list": {"data": [], "nextCursor": "more"}})
        with self.assertRaises(CodexLegacyError):
            session.models()

    def test_rpc_denies_server_initiated_requests(self):
        session = CodexLegacySession(Path("unused"), executable="codex")
        sent = []
        session._write = sent.append
        session._queue = Queue()
        session._queue.put({"id": 1, "method": "item/commandExecution/requestApproval", "params": {}})
        session._queue.put({"id": 1, "result": {"ok": True}})
        self.assertEqual(session._rpc("example"), {"ok": True})
        self.assertEqual(sent[1]["id"], 1)
        self.assertIn("error", sent[1])

    def test_stream_text_and_schema_with_no_environment(self):
        session = CodexLegacySession(Path("unused"), executable="codex")
        session._start = lambda: None
        calls = []
        def rpc(method, params):
            calls.append((method, params))
            if method == "thread/start":
                return {"thread": {"id": "thread"}}
            session._events.extend([
                {"method": "item/agentMessage/delta", "params": {"threadId": "thread", "delta": "Olá"}},
                {"method": "turn/completed", "params": {"threadId": "thread", "turn": {"id": "turn", "status": "completed"}}},
            ])
            return {"turn": {"id": "turn"}}
        session._rpc = rpc
        provider = CodexLegacyProvider(session, "model")
        schema = {"type": "object"}
        self.assertEqual(provider.chat([{"role": "user", "content": "Olá"}], json_schema=schema), "Olá")
        self.assertEqual(calls[0][1]["environments"], [])
        self.assertEqual(calls[1][1]["environments"], [])
        self.assertEqual(calls[1][1]["outputSchema"], schema)
        self.assertEqual(calls[1][1]["input"][0]["text"], "Olá")

    def test_structured_user_input_is_preserved_without_extra_json_wrapper(self):
        session = CodexLegacySession(Path("unused"), executable="codex")
        session._start = lambda: None
        calls = []
        def rpc(method, params):
            calls.append((method, params))
            if method == "thread/start":
                return {"thread": {"id": "thread"}}
            session._events.extend([
                {"method": "item/agentMessage/delta", "params": {"threadId": "thread", "delta": '{"route":"direct"}'}},
                {"method": "turn/completed", "params": {"threadId": "thread", "turn": {"id": "turn", "status": "completed"}}},
            ])
            return {"turn": {"id": "turn"}}
        session._rpc = rpc
        content = '{"message":"oi","history":[],"memory_summary":""}'
        messages = [{"role": "system", "content": "Return only the requested JSON."},
                    {"role": "user", "content": content}]
        self.assertEqual(CodexLegacyProvider(session, "model").chat(messages, json_schema={"type": "object"}),
                         '{"route":"direct"}')
        self.assertEqual(calls[0][1]["developerInstructions"], "Return only the requested JSON.")
        self.assertEqual(calls[1][1]["input"][0]["text"], content)

    def test_stream_rejects_tool_items_and_failed_turns(self):
        for event in (
            {"method": "item/started", "params": {"threadId": "thread", "item": {"type": "commandExecution"}}},
            {"method": "turn/completed", "params": {"threadId": "thread", "turn": {"id": "turn", "status": "failed"}}},
        ):
            session = CodexLegacySession(Path("unused"), executable="codex")
            session._start = lambda: None
            session.close = lambda: None
            def rpc(method, params):
                if method == "thread/start":
                    return {"thread": {"id": "thread"}}
                session._events.append(event)
                return {"turn": {"id": "turn"}}
            session._rpc = rpc
            with self.assertRaises(CodexLegacyError):
                list(session.stream("model", [{"role": "user", "content": "test"}]))


if __name__ == "__main__":
    unittest.main()
