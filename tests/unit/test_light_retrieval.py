import unittest
from dataclasses import asdict

from nexus.ai.retrieval import SearchHit
from nexus.atlas.light_retrieval import expand_hits
from nexus.local_lab import LocalLab


class GraphRetrievalTests(unittest.TestCase):
    def test_automatic_mode_requires_connected_chat_without_changing_corpus(self):
        from nexus.studio.server import StudioServer
        server = StudioServer(0, knowledge_linking=True)
        try:
            replacement = LocalLab()
            replacement.add("a.md", "Synthetic source.")
            with self.assertRaisesRegex(ValueError, "Codex ou ChatGPT"):
                server.replace_corpus(replacement)
            self.assertEqual(server.lab.documents(), [])
        finally:
            server.server_close()

    def test_shared_entity_adds_evidence_from_another_document(self):
        lab = LocalLab()
        lab.add("a.md", "Cadastro de funcionários precisa de aprovação.")
        lab.add("b.md", "A ativação requer configuração de MFA.")
        first, second = (d.parsed.chunks[0] for d in lab._documents)
        graph = {"nodes": [{"id": "conta", "evidence": [asdict(first.evidence), asdict(second.evidence)]}], "edges": []}
        seed = SearchHit(first.evidence, first.text, 1, 1, 1)
        result, trace = expand_hits((seed,), graph, lab._documents, limit=5)
        self.assertEqual([h.evidence.document_revision_id for h in result], [d.parsed.revision_id for d in lab._documents])
        self.assertEqual(trace[0]["evidence_id"], second.evidence.evidence_id)

    def test_unverified_evidence_is_never_returned(self):
        lab = LocalLab()
        lab.add("a.md", "Example source.")
        first = lab._documents[0].parsed.chunks[0]
        seed = SearchHit(first.evidence, first.text, 1, 1, 1)
        bad = {**asdict(first.evidence), "quote_sha256": "0" * 64}
        result, trace = expand_hits((seed,), {"nodes": [{"id": "x", "evidence": [bad]}], "edges": []}, lab._documents, limit=5)
        self.assertEqual(result, (seed,))
        self.assertEqual(trace, ())


if __name__ == "__main__":
    unittest.main()
