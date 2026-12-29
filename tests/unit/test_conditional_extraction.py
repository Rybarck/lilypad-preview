import unittest
from dataclasses import replace

from nexus.ingestion.text import parse_utf8, verify_span
from nexus.process.conditional_extraction import extract_conditional_requirements


class ConditionalExtractionTests(unittest.TestCase):
    def test_conditions_exceptions_and_nonexclusive_alternatives_retain_evidence(self):
        text = ("Se aprovado, envio requer autorização.\n"
                "Exceto se urgente, entrega exige vistoria.\n"
                "Cadastro requer passaporte ou identidade.\n")
        parsed = parse_utf8(text.encode(), revision_id="synthetic")
        result = extract_conditional_requirements(parsed)
        self.assertEqual([(c.action, c.prerequisites, c.guard_marker, c.guard_text) for c in result.candidates],
                         [("envio", ("autorização",), "se", "aprovado"),
                          ("entrega", ("vistoria",), "exceto se", "urgente"),
                          ("Cadastro", ("passaporte", "identidade"), None, None)])
        for item in result.candidates:
            self.assertTrue(verify_span(parsed, item.evidence))
            self.assertEqual(item.status, "candidate")
            self.assertIn(text[item.evidence.start:item.evidence.end][-1], ".")

    def test_ambiguous_contexts_do_not_become_unconditional_facts(self):
        text = ("Se aprovado, envio não requer licença.\n"
                "Se aprovado, envio requer licença ou visto.\n"
                "Pedido requer licença ou visto e seguro.\n"
                "Se aprovado; envio requer licença.\n"
                "Se aprovado, envio requer licença?\n"
                "Envio requer licença.\n")
        result = extract_conditional_requirements(parse_utf8(text.encode(), revision_id="synthetic"))
        self.assertEqual(result.candidates, ())

    def test_input_integrity_and_limits(self):
        parsed = parse_utf8("Se aprovado, envio requer licença.\nCadastro requer visto ou licença.".encode(), revision_id="r")
        self.assertTrue(extract_conditional_requirements(parsed, max_candidates=1).truncated)
        self.assertTrue(extract_conditional_requirements(parsed, max_sentences=1).truncated)
        with self.assertRaises(ValueError):
            extract_conditional_requirements(replace(parsed, text="alterado"))
        with self.assertRaises(ValueError):
            extract_conditional_requirements(parsed, max_candidates=True)


if __name__ == "__main__":
    unittest.main()
