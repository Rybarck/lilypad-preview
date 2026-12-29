import hashlib
import unittest

from nexus.atlas.graph import build_candidate_graph
from nexus.core.documents import DocumentRevision, verify_evidence_span
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


def record(tenant, revision_id, text):
    revision = DocumentRevision(tenant, revision_id, revision_id, "local://synthetic",
                                hashlib.sha256(text.encode()).hexdigest(), "scope")
    return SnapshotRecord(revision, text)


class CandidateGraphTests(unittest.TestCase):
    def test_actual_text_has_supported_edges_and_no_invented_order(self):
        docs = (record("tenant", "a", "Entrega requer licença.\nEntrega exige visto."),
                record("tenant", "b", "Licença requer registro.\nEnvio não requer seguro."))
        snapshot = ImmutableSnapshot("tenant", docs)
        graph = build_candidate_graph(snapshot)
        labels = {n.node_id: n.text for n in graph._nodes}
        pairs = {(labels[e.source_id], labels[e.target_id]) for e in graph._edges}
        self.assertEqual(pairs, {("Entrega", "licença"), ("Entrega", "visto"), ("Licença", "registro")})
        self.assertTrue(all(e.relation_type == "REQUIRES" and e.status == "candidate" for e in graph._edges))
        for edge in graph._edges:
            doc = next(d for d in docs if d.revision.revision_id == edge.evidence.document_revision_id)
            self.assertTrue(verify_evidence_span(doc.revision, doc.text, edge.evidence))
        # Exact names only: capitalization is not silently resolved as an alias.
        self.assertNotEqual(next(n.node_id for n in graph._nodes if n.text == "licença"),
                            next(n.node_id for n in graph._nodes if n.text == "Licença"))
        self.assertFalse(hasattr(graph, "expand"))

    def test_deterministic_revision_binding_and_limits(self):
        docs = (record("t", "z", "C requer D."), record("t", "a", "A requer B."))
        snap = ImmutableSnapshot("t", docs)
        reverse = ImmutableSnapshot("t", tuple(reversed(docs)))
        a, b = build_candidate_graph(snap), build_candidate_graph(reverse)
        self.assertEqual(a._nodes, b._nodes)
        self.assertEqual(a._edges, b._edges)
        self.assertTrue(build_candidate_graph(snap, max_relations=1).truncated)
        self.assertEqual(len(build_candidate_graph(snap, max_relations=1)._edges), 1)
        other = ImmutableSnapshot("other", (record("other", "a", "A requer B."),))
        self.assertNotEqual(build_candidate_graph(other)._nodes[0].node_id, a._nodes[0].node_id)
        for kwargs in ({"max_sentences": 0}, {"max_relations": True}, {"max_relations": 1001}):
            with self.assertRaises(ValueError):
                build_candidate_graph(snap, **kwargs)


if __name__ == "__main__":
    unittest.main()
