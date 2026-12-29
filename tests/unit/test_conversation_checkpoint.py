"""Checkpoint tests; real graph with fake provider, no external model."""
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nexus.conversation.agent import run_turn
from nexus.conversation.checkpoint import LocalCheckpointer, checkpoint_thread_id


class FakeProvider:
    def __init__(self):
        self.responses = iter(('{"route":"direct","query":""}', '{"text":"Olá"}'))
    def chat(self, messages, *, json_schema=None):
        return next(self.responses)


class FakeIndex:
    def search(self, query, provider, *, strategy="hybrid", limit=5):
        raise AssertionError("direct turn must not search")


class CheckpointTests(unittest.TestCase):
    def test_thread_binding_changes_with_owner_workspace_or_generation(self):
        stamp = {"namespace": "local", "generation": 1}
        original = checkpoint_thread_id("owner", "workspace", "chat", stamp)
        self.assertNotEqual(original, checkpoint_thread_id("other", "workspace", "chat", stamp))
        self.assertNotEqual(original, checkpoint_thread_id("owner", "other", "chat", stamp))
        self.assertNotEqual(original, checkpoint_thread_id("owner", "workspace", "chat", {**stamp, "generation": 2}))
        with self.assertRaises(ValueError):
            checkpoint_thread_id("owner", "workspace", "chat", {"namespace": "local", "generation": True})

    @unittest.skipUnless(importlib.util.find_spec("langgraph") is not None, "requires optional LangGraph SQLite")
    def test_real_sqlite_checkpoint_survives_reopen(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "checkpoints.sqlite3"
            thread_id = checkpoint_thread_id("owner", "workspace", "chat", {"namespace": "n", "generation": 1})
            checkpoint = LocalCheckpointer(path)
            result = run_turn(FakeProvider(), FakeIndex(), "Oi", [], checkpointer=checkpoint.saver, thread_id=thread_id)
            self.assertEqual(result.text, "Olá")
            checkpoint.close()
            reopened = LocalCheckpointer(path)
            state = reopened.saver.get({"configurable": {"thread_id": thread_id}})
            self.assertIsNotNone(state)
            self.assertEqual(state["channel_values"]["message"], "Oi")
            self.assertIsNone(reopened.saver.get({"configurable": {"thread_id": "other"}}))
            reopened.close()


if __name__ == "__main__":
    unittest.main()
