import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus.studio.server import StudioServer


class FakeManager:
    def preferred_generation_provider(self):
        return None
    def active_profile(self):
        return None
    def close(self):
        pass


class FakeCodex:
    connected = True
    def __init__(self, home):
        self.home = home
    def status(self):
        return {"connected": self.connected}
    def close(self):
        pass


class StudioProviderPersistenceTests(unittest.TestCase):
    def test_codex_model_restored_only_for_a_connected_session(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory, patch('nexus.studio.server.CodexLegacySession', FakeCodex):
            path = Path(directory) / 'conversations.sqlite3'
            server = StudioServer(0, conversation_db=path, chatgpt_manager=FakeManager())
            server.save_codex_selection('synthetic-model')
            server.server_close()
            server = StudioServer(0, conversation_db=path, chatgpt_manager=FakeManager())
            try:
                self.assertEqual(server.ai_provider_name, 'codex_legacy')
                self.assertEqual(server.ai_models[0], 'synthetic-model')
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(db.execute('SELECT value FROM nexus_studio_preferences').fetchone()[0], 'synthetic-model')
            finally:
                server.server_close()
            FakeCodex.connected = False
            try:
                server = StudioServer(0, conversation_db=path, chatgpt_manager=FakeManager())
                try:
                    self.assertFalse(server.ai_ready())
                    self.assertIsNone(server.ai_provider_name)
                    server.save_codex_selection(None)
                finally:
                    server.server_close()
            finally:
                FakeCodex.connected = True
            server = StudioServer(0, conversation_db=path, chatgpt_manager=FakeManager())
            try:
                self.assertIsNone(server.ai_provider_name)
            finally:
                server.server_close()
