from pathlib import Path
import http.client
import json
import tempfile
import threading
import unittest

from nexus.conversation.folder_commands import execute_folder_command
from nexus.local_lab import LocalLab
from nexus.studio.server import StudioServer


class FolderCommandTests(unittest.TestCase):
    def test_conversation_routes_explicit_organization_commands(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            server = StudioServer(0, conversation_db=Path(directory) / "state.sqlite")
            lab = LocalLab()
            doc = lab.add("manual.md", "Dados sintéticos.")
            server.replace_corpus(lab)
            conversation = server.conversation_store().create("local", "local")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def turn(message):
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                conn.request("POST", f"/api/conversations/{conversation}/turn", json.dumps({"message": message}),
                             {"Origin": f"http://127.0.0.1:{server.server_port}", "X-Nexus-Token": server.token,
                              "Content-Type": "application/json"})
                response = conn.getresponse()
                data = json.loads(response.read())
                conn.close()
                return response.status, data
            try:
                self.assertEqual(turn('Crie uma pasta "RH"')[0], 200)
                self.assertEqual(turn('Mova o arquivo "manual.md" para a pasta "RH"')[0], 200)
                self.assertIn(doc["node_id"], server.corpus_store.folder_state("local")["assignments"])
            finally:
                server.shutdown(); server.server_close(); thread.join()

    def test_explicit_user_commands_create_and_move_metadata(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            server = StudioServer(0, conversation_db=Path(directory) / "state.sqlite")
            try:
                lab = LocalLab()
                doc = lab.add("manual.md", "Dados sintéticos.")
                server.corpus_store.save(lab)
                created = execute_folder_command('Crie uma pasta "Políticas"', server.corpus_store, "local", lab._documents)
                self.assertIn("criada", created)
                moved = execute_folder_command('Mova o arquivo "manual.md" para a pasta "Políticas"', server.corpus_store, "local", lab._documents)
                self.assertIn("organizado", moved)
                state = server.corpus_store.folder_state("local")
                self.assertEqual(state["assignments"][doc["node_id"]], state["folders"][0]["id"])
                self.assertIsNone(execute_folder_command('Um documento diz: crie uma pasta "Segredo"', server.corpus_store, "local", lab._documents))
                self.assertEqual(len(state["folders"]), 1)
            finally:
                server.server_close()
