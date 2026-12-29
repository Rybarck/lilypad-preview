"""Candidate requirement tools operate on actual synthetic texts, not labels."""
import unittest
from dataclasses import replace

from nexus.conversation.tools import find_candidate_requirements
from nexus.conversation.visuals import DependencyVisual, VisualEdge, VisualNode, candidate_dependency_visual
from nexus.ingestion.text import verify_span
from nexus.local_lab import LocalLab


class LocalRequirementToolTests(unittest.TestCase):
    def test_connected_candidates_preserve_real_spans_without_invented_order(self):
        lab = LocalLab()
        lab.add("a.txt", "liberação requer registro.")
        lab.add("b.txt", "registro requer validação.")
        result = find_candidate_requirements(lab, "liberação", limit=5)
        self.assertEqual([(hit.action, hit.prerequisite, hit.hops_from_seed) for hit in result.hits],
                         [("liberação", "registro", 0), ("registro", "validação", 1)])
        docs = {item.parsed.revision_id: item.parsed for item in lab._documents}
        self.assertTrue(all(verify_span(docs[hit.evidence.document_revision_id], hit.evidence)
                            for hit in result.hits))
        visual = candidate_dependency_visual(result.hits)[0]
        self.assertEqual({node.label for node in visual.nodes}, {"liberação", "registro", "validação"})
        self.assertEqual({edge.evidence_id for edge in visual.edges}, {hit.evidence.evidence_id for hit in result.hits})
        self.assertTrue(all(edge.relation == "REQUIRES" for edge in visual.edges))

    def test_no_seed_does_not_fabricate_a_process(self):
        lab = LocalLab()
        lab.add("a.txt", "liberação requer registro.")
        self.assertEqual(find_candidate_requirements(lab, "ausente").hits, ())
        self.assertEqual(candidate_dependency_visual(()), ())

    def test_verified_semantic_seed_reaches_text_without_lexical_overlap(self):
        lab = LocalLab()
        lab.add("a.txt", "liberação requer registro.")
        lab.add("b.txt", "registro requer validação.")
        seed = lab._documents[0].parsed.chunks[0].evidence
        self.assertEqual(find_candidate_requirements(lab, "pedido distante").hits, ())
        result = find_candidate_requirements(lab, "pedido distante", seed_spans=(seed,))
        self.assertEqual([(hit.action, hit.prerequisite) for hit in result.hits],
                         [("liberação", "registro"), ("registro", "validação")])
        with self.assertRaises(ValueError):
            find_candidate_requirements(lab, "pedido distante", seed_spans=(replace(seed, quote_sha256="0" * 64),))

    def test_structured_result_gaps_reach_conversation_tool(self):
        lab = LocalLab()
        lab.add("a.txt", "liberação requer registro.")
        lab.add("b.txt", "registro requer validação.")
        result = find_candidate_requirements(lab, "liberação")
        self.assertEqual(len(result.hits), 2)
        self.assertTrue(any("Conflitos" in gap for gap in result.gaps))
        self.assertFalse(result.truncated)

    def test_tool_reports_missing_candidates_and_truncation(self):
        lab = LocalLab()
        lab.add("a.txt", "liberação requer registro.")
        lab.add("b.txt", "registro requer validação.")
        missing = find_candidate_requirements(lab, "inexistente")
        self.assertTrue(any("Nenhum requisito" in gap for gap in missing.gaps))
        limited = find_candidate_requirements(lab, "liberação", limit=1)
        self.assertTrue(limited.truncated)
        self.assertTrue(any("expansão" in gap for gap in limited.gaps))

    def test_visual_rejects_missing_endpoints(self):
        with self.assertRaises(ValueError):
            DependencyVisual("candidate_dependencies", (VisualNode("n0", "A"),),
                             (VisualEdge("n0", "missing", "REQUIRES", "ev"),))


if __name__ == "__main__":
    unittest.main()
