"""Local procedural result uses real synthetic source spans."""
import json
import unittest

from nexus.local_lab import LocalLab
from nexus.process.local_retrieval import explore_local_requirements


class LocalProceduralRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.lab = LocalLab()
        self.texts = {"inicio.txt": "liberação requer registro.",
                      "regra.txt": "registro requer validação.",
                      "outro.txt": "transporte requer seguro."}
        for name, text in self.texts.items():
            self.lab.add(name, text)

    def test_expands_candidates_with_verified_source_and_no_implied_order(self):
        result = explore_local_requirements(self.lab, "liberação")
        self.assertEqual(result.status, "partial")
        self.assertEqual([(r.action, r.prerequisite, r.hops_from_seed) for r in result.requirements],
                         [("liberação", "registro", 0), ("registro", "validação", 1)])
        for relation in result.requirements:
            source = relation.evidence
            self.assertEqual(source.text, self.texts[source.document][source.span.start:source.span.end])
            self.assertEqual((relation.relation_type, relation.status), ("REQUIRES", "candidate"))
        self.assertEqual([event.stage for event in result.trace], ["bm25", "lexical_seed_search", "candidate_expansion", "conditional_extraction", "literal_conflict_scan"])
        self.assertTrue(any("ordem não foram avaliados" in gap for gap in result.gaps))
        self.assertEqual([event.result_count for event in result.trace], [1, 1, 2, 0, 0])
        json.dumps(result.to_dict(), ensure_ascii=False)

    def test_absence_and_budget_limits_are_explicit(self):
        missing = explore_local_requirements(self.lab, "inexistente")
        self.assertEqual((missing.status, missing.baseline, missing.requirements), ("not_found", (), ()))
        self.assertTrue(any("Nenhum requisito" in gap for gap in missing.gaps))
        limited = explore_local_requirements(self.lab, "liberação", limit=1, max_hops=0)
        self.assertTrue(limited.truncated)
        self.assertTrue(any("limite" in gap for gap in limited.gaps))
        with self.assertRaises(ValueError):
            explore_local_requirements(self.lab, "liberação", limit=True)
        with self.assertRaises(ValueError):
            explore_local_requirements(self.lab, "liberação", max_hops=6)

    def test_conditional_candidate_is_scoped_to_retrieved_sources(self):
        lab = LocalLab()
        lab.add("cond.txt", "Se aprovado, liberação requer registro.")
        lab.add("outro.txt", "Se urgente, transporte exige seguro.")
        result = explore_local_requirements(lab, "liberação")
        self.assertEqual(len(result.conditional_requirements), 1)
        item = result.conditional_requirements[0]
        self.assertEqual((item.action, item.guard_marker, item.guard_text, item.prerequisites),
                         ("liberação", "se", "aprovado", ("registro",)))
        self.assertEqual(item.evidence.document, "cond.txt")
        self.assertEqual(result.trace[-2].result_count, 1)
        self.assertEqual(result.requirements, ())

    def test_verified_semantic_seed_enables_conditional_candidate_without_word_overlap(self):
        lab = LocalLab()
        lab.add("cond.txt", "Se aprovado, liberação requer registro.")
        seed = lab._documents[0].parsed.chunks[0].evidence
        self.assertEqual(explore_local_requirements(lab, "consulta distante").conditional_requirements, ())
        result = explore_local_requirements(lab, "consulta distante", seed_spans=(seed,))
        self.assertEqual(result.status, "partial")
        self.assertEqual(len(result.conditional_requirements), 1)
        self.assertEqual(result.conditional_requirements[0].guard_text, "aprovado")
        from dataclasses import replace
        with self.assertRaises(ValueError):
            explore_local_requirements(lab, "consulta distante", seed_spans=(replace(seed, quote_sha256="0" * 64),))

    def test_literal_conflict_requires_both_sources_and_a_relevant_seed(self):
        lab = LocalLab()
        lab.add("a.txt", "Acesso requer aprovação.")
        lab.add("b.txt", "Acesso não requer aprovação.")
        lab.add("c.txt", "Compra requer orçamento.")
        result = explore_local_requirements(lab, "Acesso")
        self.assertEqual(len(result.conflicts), 1)
        conflict = result.conflicts[0]
        self.assertEqual((conflict.positive.document, conflict.negative.document), ("a.txt", "b.txt"))
        self.assertNotEqual(conflict.positive.span.evidence_id, conflict.negative.span.evidence_id)
        self.assertEqual(result.trace[-1].result_count, 1)
        self.assertEqual(explore_local_requirements(lab, "inexistente").conflicts, ())

    def test_modified_source_evidence_is_rejected(self):
        class TamperedLab(LocalLab):
            def search_requirement_neighbors(self, *args, **kwargs):
                result = super().search_requirement_neighbors(*args, **kwargs)
                result["results"][0]["text"] = "conteúdo adulterado"
                return result
        lab = TamperedLab()
        lab.add("fonte.txt", "liberação requer registro.")
        with self.assertRaisesRegex(ValueError, "evidence failed"):
            explore_local_requirements(lab, "liberação")


if __name__ == "__main__":
    unittest.main()
