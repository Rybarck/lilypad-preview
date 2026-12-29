import json
import sqlite3
import tempfile
from pathlib import Path

from nexus.local_lab import LocalLab
from nexus.studio.corpus import LocalCorpusStore


def test_legacy_ids_survive_reload_and_deletion():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "corpus.sqlite"
        db = sqlite3.connect(path)
        db.execute("CREATE TABLE nexus_workspace_versions (owner_id TEXT, workspace_id TEXT, generation INTEGER)")
        db.execute("INSERT INTO nexus_workspace_versions VALUES ('local', 'local', 1)")
        db.execute("CREATE TABLE nexus_local_corpus (id INTEGER PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL)")
        payload = json.dumps([["a.md", "[[b]]"], ["b.md", "destino"]], separators=(",", ":"))
        db.execute("INSERT INTO nexus_local_corpus VALUES (1, ?, ?)", (payload, LocalCorpusStore._digest(payload)))
        db.commit()
        db.close()
        store = LocalCorpusStore(path)
        original = store.load()
        ids = [doc.node_id for doc in original._documents]
        assert [doc.node_id for doc in store.load()._documents] == ids
        replacement = LocalLab()
        remaining = original._documents[1]
        replacement.add(remaining.name, remaining.parsed.text, node_id=remaining.node_id)
        store.save(replacement)
        store.close()
        store = LocalCorpusStore(path)
        assert store.load().documents()[0]["node_id"] == ids[1]
        store.close()
