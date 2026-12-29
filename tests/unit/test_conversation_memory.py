"""Conversation summary tests use a fake model, never external credentials."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from threading import Event

from nexus.conversation.memory import prepare_memory
from nexus.conversation.store import ConversationStore


class FakeSummaryProvider:
    def __init__(self, output='{"summary":"Resumo não verificado."}'):
        self.output, self.calls = output, []
    def chat(self, messages, *, json_schema=None):
        self.calls.append((messages, json_schema))
        return self.output


class ConversationMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.store = ConversationStore(Path(self.temp.name) / "chat.sqlite3")
        self.chat = self.store.create("alice", "work")
        for i in range(11):
            self.store.append_turn("alice", "work", self.chat, f"Pergunta {i}", f"Resposta {i}")
        self.stamp = {"namespace": "v", "generation": 1}
    def tearDown(self):
        self.store.close()
        self.temp.cleanup()
    def messages(self):
        return self.store.get("alice", "work", self.chat)["messages"]

    def test_progressive_summary_persists_and_resets_on_workspace_change(self):
        provider = FakeSummaryProvider()
        summary, history = prepare_memory(self.store, provider, "alice", "work", self.chat, self.messages(), self.stamp)
        self.assertEqual(summary, "Resumo não verificado.")
        self.assertLessEqual(len(history), 20)
        self.assertEqual(len(provider.calls), 1)
        self.assertIn("untrusted data", provider.calls[0][0][0]["content"])
        again = prepare_memory(self.store, provider, "alice", "work", self.chat, self.messages(), self.stamp)
        self.assertEqual(again, (summary, history))
        self.assertEqual(len(provider.calls), 1)
        changed = {**self.stamp, "generation": 2}
        prepare_memory(self.store, provider, "alice", "work", self.chat, self.messages(), changed)
        self.assertEqual(len(provider.calls), 2)
        self.assertEqual(json.loads(provider.calls[-1][0][1]["content"])["previous_summary"], "")

    def test_invalid_summary_does_not_persist(self):
        provider = FakeSummaryProvider('{"summary":"x","summary":"y"}')
        with self.assertRaises(ValueError):
            prepare_memory(self.store, provider, "alice", "work", self.chat, self.messages(), self.stamp)
        self.assertIsNone(self.store.get_summary("alice", "work", self.chat))

    def test_cancellation_during_summary_discards_result(self):
        cancelled = Event()
        class CancellingProvider(FakeSummaryProvider):
            def chat(self, messages, *, json_schema=None):
                cancelled.set()
                return super().chat(messages, json_schema=json_schema)
        with self.assertRaises(InterruptedError):
            prepare_memory(self.store, CancellingProvider(), "alice", "work", self.chat,
                           self.messages(), self.stamp, cancel=cancelled)
        self.assertIsNone(self.store.get_summary("alice", "work", self.chat))

    def test_summary_scope_and_monotonicity(self):
        provider = FakeSummaryProvider()
        prepare_memory(self.store, provider, "alice", "work", self.chat, self.messages(), self.stamp)
        saved = self.store.get_summary("alice", "work", self.chat)
        with self.assertRaises(PermissionError):
            self.store.get_summary("bob", "work", self.chat)
        with self.assertRaises(ValueError):
            self.store.save_summary("alice", "work", self.chat, self.messages()[0]["id"], "old", self.stamp)
        self.assertEqual(self.store.get_summary("alice", "work", self.chat), saved)


if __name__ == "__main__":
    unittest.main()
