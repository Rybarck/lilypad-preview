import unittest
import math

from nexus.local_lab import LocalLab, MAX_DOCUMENT_BYTES


class LocalLabTests(unittest.TestCase):
    def test_atlas_explicit_wikilinks_and_markdown_links_have_source_evidence(self):
        lab = LocalLab()
        source = "Guia: [[Destino#Seção|ver]] e [outro](Outro%20arquivo.md)."
        lab.add("guia.md", source)
        lab.add("Destino.md", "Destino de teste.")
        lab.add("Outro arquivo.md", "Outro destino.")
        links = lab.atlas_snapshot()["explicit_links"]
        self.assertEqual(len(links), 2)
        self.assertEqual({link["reference"] for link in links}, {"[[Destino#Seção|ver]]", "[outro](Outro%20arquivo.md)"})
        for link in links:
            self.assertEqual(source[link["span"]["start"]:link["span"]["end"]], link["text"])
            self.assertIn(link["reference"], link["text"])

    def test_atlas_explicit_links_ignore_external_missing_and_ambiguous_destinations(self):
        lab = LocalLab()
        lab.add("guia.md", "[[Mesmo]] [[Inexistente]] [externo](https://example.com/Mesmo)")
        lab.add("Mesmo.md", "Primeiro.")
        lab.add("Mesmo", "Segundo.")
        self.assertEqual(lab.atlas_snapshot()["explicit_links"], [])

    def test_atlas_does_not_treat_code_examples_as_links(self):
        lab = LocalLab()
        lab.add("guia.md", "Exemplo `[[Destino]]`.\n```md\n[[Destino]]\n```\n    [[Destino]]\n")
        lab.add("Destino.md", "Destino.")
        self.assertEqual(lab.atlas_snapshot()["explicit_links"], [])

    def test_atlas_never_connects_documents_for_shared_words(self):
        lab = LocalLab()
        lab.add("a.txt", "Autorização de cadastro exige conferência.")
        lab.add("b.txt", "Conferência do cadastro acompanha autorização.")
        result = lab.atlas_snapshot()
        self.assertEqual(result["document_links"], [])
        self.assertEqual(result["explicit_links"], [])

    def test_atlas_exposes_unresolved_aliases_and_backlinks(self):
        lab = LocalLab()
        source = lab.add("source.md", "[[aprovador]] [[pendente]] [[aprovador]]")
        target = lab.add("target.md", "---\naliases: [aprovador]\n---\nTexto.")
        result = lab.atlas_snapshot()
        self.assertEqual(result["resolved_links"][source["node_id"]][target["node_id"]], 2)
        self.assertEqual(result["backlinks"][target["node_id"]][source["node_id"]], 2)
        self.assertEqual(result["unresolved_links"][source["node_id"]]["pendente"], 1)
        self.assertEqual(len(result["explicit_links"]), 2)

    def test_atlas_unresolved_reference_contains_source_span(self):
        lab = LocalLab()
        source = "Veja [[inexistente|aqui]]."
        doc = lab.add("a.md", source)
        result = lab.atlas_snapshot()
        pending = result["unresolved_references"][0]
        self.assertEqual(pending["source_id"], doc["node_id"])
        self.assertEqual(pending["target"], "inexistente")
        self.assertEqual(source[pending["span"]["start"]:pending["span"]["end"]], pending["text"])

    def test_atlas_does_not_connect_documents_for_one_matching_word(self):
        lab = LocalLab()
        lab.add("a.txt", "cadastro aprovação")
        lab.add("b.txt", "cadastro conclusão")
        self.assertEqual(lab.atlas_snapshot()["document_links"], [])

    def test_atlas_snapshot_exposes_bounded_real_excerpts_with_source_spans(self):
        lab = LocalLab()
        source = ("Texto de referência real. " * 30 + "\n") * 20
        lab.add("exemplo.txt", source)
        result = lab.atlas_snapshot()
        self.assertEqual(len(result["fragments"]), 8)
        self.assertTrue(result["fragments_truncated"])
        for item in result["fragments"]:
            span = item["span"]
            self.assertEqual(item["text"], source[span["start"]:span["end"]])
            self.assertEqual(span["document_revision_id"], result["documents"][0]["revision_id"])

    def test_search_returns_exact_source_span_and_no_fabricated_result(self):
        lab = LocalLab()
        source = "Aprovação necessária.\nConfigure MFA para acesso."
        lab.add("fonte.md", source)
        result = lab.search("aprovação MFA")
        self.assertEqual(result["status"], "partial")
        found = result["results"][0]
        self.assertEqual(found["text"], source[found["span"]["start"]:found["span"]["end"]])
        self.assertEqual(found["matched_terms"], ["aprovação", "mfa"])
        self.assertEqual(lab.search("inexistente")["status"], "not_found")
        self.assertEqual(lab.search("inexistente")["results"], [])

    def test_demo_replaces_corpus_and_searches_actual_content(self):
        lab = LocalLab()
        lab.add("old.txt", "conteúdo anterior")
        lab.load_demo()
        self.assertEqual(len(lab.documents()), 5)
        self.assertFalse(lab.search("anterior")["results"])
        self.assertTrue(any("MFA" in r["text"] for r in lab.search("MFA")["results"]))

    def test_rejects_unbounded_and_invalid_input(self):
        lab = LocalLab()
        for name, text in (("", "text"), ("a", " "), ("a", "x" * (MAX_DOCUMENT_BYTES + 1))):
            with self.assertRaises(ValueError):
                lab.add(name, text)
        for query, limit in (("", 5), ("a" * 1001, 5), ("a", True), ("a", 21)):
            with self.assertRaises(ValueError):
                lab.search(query, limit)

    def test_bm25_uses_term_frequency_and_resets_statistics_on_demo(self):
        lab = LocalLab()
        lab.add("a.txt", "maçã pera")
        lab.add("b.txt", "maçã maçã pera")
        overlap = lab.search("maçã", strategy="lexical_overlap")
        bm25 = lab.search("maçã", strategy="bm25")
        self.assertEqual(overlap["results"][0]["document"], "a.txt")
        self.assertEqual(bm25["results"][0]["document"], "b.txt")
        self.assertEqual(bm25["strategy"], "bm25")
        self.assertTrue(all(result["span"]["quote_sha256"] for result in bm25["results"]))
        lab.load_demo()
        self.assertEqual(lab.search("maçã", strategy="bm25")["results"], [])
        with self.assertRaises(ValueError):
            lab.search("qualquer", strategy="inexistente")

    def test_bm25_accounts_for_unmatched_chunks_and_limits_top_results(self):
        lab = LocalLab()
        lab.add("a.txt", "alfa beta")
        lab.add("b.txt", "alfa alfa beta")
        lab.add("c.txt", "delta gama kappa lambda")
        result = lab.search("alfa", limit=1, strategy="bm25")
        self.assertEqual([item["document"] for item in result["results"]], ["b.txt"])
        # The unrelated chunk contributes to corpus size and average length,
        # even though no per-term counts are retained for it.
        avg_length = 3
        idf = math.log(1 + (3 - 2 + 0.5) / (2 + 0.5))
        expected = idf * (2 * 2.2) / (2 + 1.2 * (0.25 + 0.75 * 3 / avg_length))
        self.assertEqual(result["results"][0]["score"], round(expected, 6))
        self.assertEqual(lab.search("delta", strategy="lexical_overlap")["results"][0]["document"], "c.txt")

    def test_candidate_extraction_uses_imported_text_and_preserves_source(self):
        lab = LocalLab()
        source = "Envio exige autorização.\nEnvio não requer seguro."
        lab.add("fonte.txt", source)
        result = lab.requirement_candidates()
        self.assertEqual(len(result["candidates"]), 1)
        item = result["candidates"][0]
        self.assertEqual((item["action"], item["prerequisite"], item["status"]), ("Envio", "autorização", "candidate"))
        self.assertEqual(item["text"], source[item["span"]["start"]:item["span"]["end"]])
        self.assertFalse(result["truncated"])

    def test_requirement_neighbors_follow_actual_shared_labels_with_bounded_hops(self):
        lab = LocalLab()
        documents = {"a.txt": "alpha requer registro.", "b.txt": "registro requer vistoria.",
                     "c.txt": "vistoria requer laudo.", "d.txt": "laudo requer registro.",
                     "e.txt": "transporte requer seguro."}
        for name, text in documents.items():
            lab.add(name, text)
        result = lab.search_requirement_neighbors("alpha", max_hops=1)
        self.assertEqual([(item["document"], item["hops_from_seed"]) for item in result["results"]],
                         [("a.txt", 0), ("b.txt", 1), ("d.txt", 1)])
        self.assertTrue(result["truncated"])
        for item in result["results"]:
            span = item["span"]
            self.assertEqual(item["text"], documents[item["document"]][span["start"]:span["end"]])
            self.assertEqual(item["status"], "candidate")
        complete = lab.search_requirement_neighbors("alpha", max_hops=3)
        self.assertEqual({item["document"] for item in complete["results"]},
                         {"a.txt", "b.txt", "c.txt", "d.txt"})
        self.assertFalse(complete["truncated"])
        self.assertEqual(lab.search_requirement_neighbors("desconhecido")["status"], "not_found")

    def test_requirement_neighbors_report_limits_and_reject_invalid_bounds(self):
        lab = LocalLab()
        lab.add("a.txt", "alpha requer registro.")
        lab.add("b.txt", "registro requer vistoria.")
        self.assertTrue(lab.search_requirement_neighbors("alpha", limit=1)["truncated"])
        self.assertTrue(lab.search_requirement_neighbors("alpha", max_hops=0)["truncated"])
        for options in ({"limit": True}, {"limit": 0}, {"max_hops": True}, {"max_hops": 6}):
            with self.assertRaises(ValueError):
                lab.search_requirement_neighbors("alpha", **options)

    def test_requirement_neighbors_mark_seed_cap_as_potentially_truncated(self):
        lab = LocalLab()
        for index in range(20):
            lab.add(f"{index}.txt", "alpha requer registro.")
        result = lab.search_requirement_neighbors("alpha")
        self.assertEqual(len(result["results"]), 20)
        self.assertTrue(result["truncated"])


if __name__ == "__main__":
    unittest.main()
