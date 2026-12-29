import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus.conversation.store import ConversationStore


class ConversationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "conversations.sqlite"
        self.store = ConversationStore(self.path)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_restart_messages_title_metadata_and_search(self):
        conversation = self.store.create("alice", "workspace")
        first = self.store.append("alice", "workspace", conversation, "user", "Qual o processo de acesso?")
        self.store.append("alice", "workspace", conversation, "assistant", "Solicite aprovação.",
                          metadata={"evidence": ["synthetic-1"]})
        self.assertEqual(self.store.list("alice", "workspace", query="processo")[0]["id"], conversation)
        self.store.close()
        self.store = ConversationStore(self.path)
        saved = self.store.get("alice", "workspace", conversation)
        self.assertEqual(saved["title"], "Qual o processo de acesso?")
        self.assertEqual(saved["messages"][0]["id"], first["id"])
        self.assertEqual(saved["messages"][1]["metadata"], {"evidence": ["synthetic-1"]})
        self.store.rename("alice", "workspace", conversation, "Novo título")
        self.assertEqual(self.store.get("alice", "workspace", conversation)["title"], "Novo título")
        self.assertEqual(self.store.list("alice", "workspace", query="TÍTULO")[0]["id"], conversation)

    def test_owner_workspace_and_nonexistent_ids_fail_equally(self):
        conversation = self.store.create("alice", "one")
        self.store.append("alice", "one", conversation, "user", "Texto sintético")
        for owner, workspace, ident in (("bob", "one", conversation), ("alice", "two", conversation),
                                        ("alice", "one", "not-found")):
            if (owner, workspace) != ("alice", "one"):
                self.assertEqual(self.store.list(owner, workspace), [])
            for action in (lambda: self.store.get(owner, workspace, ident),
                           lambda: self.store.rename(owner, workspace, ident, "Título"),
                           lambda: self.store.delete(owner, workspace, ident),
                           lambda: self.store.append(owner, workspace, ident, "user", "Novo")):
                with self.assertRaisesRegex(PermissionError, "^conversation unavailable$"):
                    action()
        self.assertEqual(len(self.store.get("alice", "one", conversation)["messages"]), 1)

    def test_delete_is_scoped_and_cascades_messages(self):
        conversation = self.store.create("alice", "one")
        self.store.append("alice", "one", conversation, "user", "Texto sintético")
        self.store.delete("alice", "one", conversation)
        self.assertEqual(self.store.list("alice", "one"), [])
        self.assertEqual(self.store._db.execute("SELECT count(*) FROM nexus_messages").fetchone()[0], 0)
        with self.assertRaises(PermissionError):
            self.store.get("alice", "one", conversation)

    def test_branch_edits_or_regenerates_without_changing_original(self):
        original = self.store.create("alice", "one")
        first_user, first_answer = self.store.append_turn("alice", "one", original, "Primeira", "Resposta 1")
        second_user, second_answer = self.store.append_turn("alice", "one", original, "Segunda", "Resposta 2")
        edited, message = self.store.branch("alice", "one", original, second_user["id"], mode="edit")
        regenerated, regen_message = self.store.branch("alice", "one", original, second_answer["id"], mode="regenerate")
        self.assertEqual((message, regen_message), ("Segunda", "Segunda"))
        for conversation in (edited, regenerated):
            self.assertEqual([m["content"] for m in self.store.get("alice", "one", conversation)["messages"]],
                             ["Primeira", "Resposta 1"])
        self.assertEqual(len(self.store.get("alice", "one", original)["messages"]), 4)
        with self.assertRaises(PermissionError):
            self.store.branch("bob", "one", original, first_user["id"], mode="edit")
        with self.assertRaises(PermissionError):
            self.store.branch("alice", "one", original, first_answer["id"], mode="edit")
        self.assertEqual(len(self.store.list("alice", "one")), 3)

    def test_regeneration_requires_reattaching_temporary_sources(self):
        conversation = self.store.create("alice", "one")
        _, assistant = self.store.append_turn("alice", "one", conversation, "Leia o arquivo", "Resposta",
                                               metadata={"temporary_attachments": True})
        with self.assertRaisesRegex(ValueError, "anexos temporários"):
            self.store.branch("alice", "one", conversation, assistant["id"], mode="regenerate")
        self.assertEqual(len(self.store.list("alice", "one")), 1)

    def test_bounds_and_invalid_inputs_fail_without_write(self):
        conversation = self.store.create("alice", "one")
        for owner, workspace in (("", "one"), ("alice", " "), ("x" * 257, "one")):
            with self.assertRaises(ValueError):
                self.store.create(owner, workspace)
        for role, content, metadata in (("system", "hello", None), ("user", "", None),
                                        ("user", "ok", {"x": float("nan")}),
                                        ("user", "ok", {"x": "a" * 20_001})):
            with self.assertRaises(ValueError):
                self.store.append("alice", "one", conversation, role, content, metadata=metadata)
        self.assertEqual(self.store.get("alice", "one", conversation)["messages"], [])
        with patch("nexus.conversation.store.MAX_MESSAGES", 1):
            self.store.append("alice", "one", conversation, "user", "primeira")
            with self.assertRaisesRegex(ValueError, "message limit"):
                self.store.append("alice", "one", conversation, "assistant", "segunda")
        with patch("nexus.conversation.store.MAX_CONVERSATIONS", 1):
            with self.assertRaisesRegex(ValueError, "conversation limit"):
                self.store.create("alice", "one")

    def test_concurrent_appends_are_atomic(self):
        conversation = self.store.create("alice", "one")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            messages = list(pool.map(lambda i: self.store.append("alice", "one", conversation,
                                                                 "user", f"message {i}"), range(20)))
        saved = self.store.get("alice", "one", conversation)["messages"]
        self.assertEqual(len(saved), 20)
        self.assertEqual({m["id"] for m in saved}, {m["id"] for m in messages})

    def test_append_turn_rolls_back_when_second_insert_fails(self):
        conversation = self.store.create("alice", "one")
        self.store._db.execute("""CREATE TRIGGER reject_reply BEFORE INSERT ON nexus_messages
                                  WHEN NEW.role = 'assistant'
                                  BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.append_turn("alice", "one", conversation, "primeira", "resposta")
        saved = self.store.get("alice", "one", conversation)
        self.assertEqual(saved["messages"], [])
        self.assertEqual(saved["title"], "Nova conversa")
        self.store._db.execute("DROP TRIGGER reject_reply")
        pair = self.store.append_turn("alice", "one", conversation, "primeira", "resposta",
                                      metadata={"evidence": ["synthetic"]})
        self.assertEqual([message["role"] for message in pair], ["user", "assistant"])
        self.assertEqual(pair[0]["metadata"], {})
        self.assertEqual(pair[1]["metadata"], {"evidence": ["synthetic"]})
        saved = self.store.get("alice", "one", conversation)
        self.assertEqual(saved["title"], "primeira")
        self.assertEqual(saved["messages"], list(pair))

    def test_append_turn_limit_is_atomic(self):
        conversation = self.store.create("alice", "one")
        with patch("nexus.conversation.store.MAX_MESSAGES", 1):
            with self.assertRaisesRegex(ValueError, "message limit"):
                self.store.append_turn("alice", "one", conversation, "pergunta", "resposta")
        self.assertEqual(self.store.get("alice", "one", conversation)["messages"], [])

    def test_concurrent_turns_across_connections_never_interleave(self):
        conversation = self.store.create("alice", "one")
        second = ConversationStore(self.path)
        try:
            def write(index):
                target = self.store if index % 2 else second
                return target.append_turn("alice", "one", conversation, f"question {index}", f"answer {index}")
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(write, range(20)))
            messages = self.store.get("alice", "one", conversation)["messages"]
            self.assertEqual(len(messages), 40)
            self.assertEqual({message["id"] for message in messages},
                             {message["id"] for pair in results for message in pair})
            for user, reply in zip(messages[::2], messages[1::2]):
                self.assertEqual((user["role"], reply["role"]), ("user", "assistant"))
                self.assertEqual(user["content"].split()[-1], reply["content"].split()[-1])
        finally:
            second.close()


if __name__ == "__main__":
    unittest.main()
