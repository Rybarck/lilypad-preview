import unittest
from dataclasses import replace

from nexus.atlas import extract_requirements
from nexus.core.models import ClaimStatus, Origin, RelationType
from nexus.ingestion.text import parse_utf8, verify_span


class RequirementExtractionTests(unittest.TestCase):
    def test_real_text_produces_candidates_with_unicode_evidence(self):
        text = "# Procedimento\r\nA remessa exige autorização técnica.\r\nPagamento requer fatura válida."
        parsed = parse_utf8(text.encode(), revision_id="revision-x", max_chunk_chars=12)
        result = extract_requirements(parsed)
        self.assertEqual([(r.action, r.prerequisite) for r in result.relations], [
            ("A remessa", "autorização técnica"), ("Pagamento", "fatura válida")])
        for relation in result.relations:
            self.assertEqual(relation.relation_type, RelationType.REQUIRES)
            self.assertEqual(relation.origin, Origin.EXPLICIT)
            self.assertEqual(relation.status, ClaimStatus.CANDIDATE)
            self.assertTrue(verify_span(parsed, relation.evidence))
            self.assertEqual(text[relation.evidence.start:relation.evidence.end].count("\n"), 0)
        self.assertFalse(result.truncated)

    def test_no_inference_from_negation_alternatives_conditions_or_questions(self):
        text = ("Reembolso não requer recibo.\nEntrega requer visto ou licença.\n"
                "Viagem exige documento se aprovada.\nFatura requer visto e aceite.\n"
                "Relatório exige assinatura?\nAntes do envio, revisão exige autorização.\n"
                "Produto não apenas exige licença.\n"
                "Operação requer licença exige aprovação.\n")
        parsed = parse_utf8(text.encode(), revision_id="revision-y")
        self.assertEqual(extract_requirements(parsed).relations, ())

    def test_absence_and_unrelated_content_do_not_create_relationships(self):
        parsed = parse_utf8("O responsável registra a solicitação.\nA senha foi alterada.".encode(), revision_id="r")
        self.assertEqual(extract_requirements(parsed).relations, ())
        self.assertEqual(extract_requirements(parse_utf8(b"", revision_id="empty")).relations, ())

    def test_semicolon_context_is_not_split_into_unconditional_candidates(self):
        text = ("Se aprovado; Entrega requer licença.\n"
                "Entrega requer licença; caso aprovado.\n"
                "If approved; Shipping requires permit.\n"
                "Se autorizado;\n  \nEntrega requer visto.\n"
                "Outro pedido requer registro.\n"
                "Primeira ação requer aceite; segunda ação requer assinatura.\n")
        parsed = parse_utf8(text.encode(), revision_id="semicolon-context")
        result = extract_requirements(parsed)
        self.assertEqual([(item.action, item.prerequisite) for item in result.relations],
                         [("Outro pedido", "registro")])
        self.assertTrue(verify_span(parsed, result.relations[0].evidence))

    def test_limits_and_digest(self):
        parsed = parse_utf8(b"Shipping requires permit.\nInvoice requires approval.", revision_id="r")
        self.assertTrue(extract_requirements(parsed, max_sentences=1).truncated)
        limited = extract_requirements(parsed, max_relations=1)
        self.assertEqual(len(limited.relations), 1)
        self.assertTrue(limited.truncated)
        for args in ({"max_sentences": 0}, {"max_relations": True}, {"max_relations": 1001}):
            with self.assertRaises(ValueError):
                extract_requirements(parsed, **args)
        with self.assertRaises(ValueError):
            extract_requirements(replace(parsed, text="tampered"))


if __name__ == "__main__":
    unittest.main()
