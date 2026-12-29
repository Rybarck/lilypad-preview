import json
import unittest

from nexus.ai.pipeline import answer_question
from nexus.ingestion.text import parse_utf8


class FakeHit:
    def __init__(self):
        chunk = parse_utf8("Conta requer aprovação.".encode(), revision_id="synthetic").chunks[0]
        self.evidence, self.text = chunk.evidence, chunk.text


class FakeIndex:
    def __init__(self, hits):
        self.hits = hits

    def search(self, query, provider, *, strategy, limit):
        return self.hits


class FakeChat:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def chat(self, messages, *, json_schema=None):
        self.calls.append((messages, json_schema))
        return self.response


class GroundedPipelineTests(unittest.TestCase):
    def test_valid_citation_and_gap(self):
        chat = FakeChat(json.dumps({"claims": [{"text": "É necessária aprovação.", "sources": [0]}],
                                    "gaps": ["Responsável não identificado."]}))
        result = answer_question("Como criar conta?", FakeIndex((FakeHit(),)), object(), chat)
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.claims[0].evidence[0].document_revision_id, "synthetic")
        self.assertEqual(len(chat.calls), 1)
        self.assertIn("untrusted data", chat.calls[0][0][0]["content"])
        self.assertIn("zero-based", chat.calls[0][0][0]["content"])
        self.assertEqual(chat.calls[0][1]["properties"]["claims"]["items"]["properties"]["sources"]["minItems"], 1)

    def test_empty_retrieval_abstains_without_call(self):
        chat = FakeChat("unused")
        result = answer_question("Onde?", FakeIndex(()), object(), chat)
        self.assertEqual(result.status, "not_found")
        self.assertEqual(chat.calls, [])

    def test_omits_claims_with_missing_or_fabricated_citations(self):
        for refs in ([], [1], [True], [0, 0]):
            chat = FakeChat(json.dumps({"claims": [{"text": "Afirmação", "sources": refs}], "gaps": []}))
            result = answer_question("Pergunta?", FakeIndex((FakeHit(),)), object(), chat)
            self.assertEqual(result.claims, ())
            self.assertEqual(result.status, "not_found")
            self.assertTrue(any("referências válidas" in gap for gap in result.gaps))

    def test_keeps_valid_claims_and_reports_omitted_invalid_citations(self):
        chat = FakeChat(json.dumps({"claims": [
            {"text": "Afirmação sem fonte", "sources": [8]},
            {"text": "Afirmação citada", "sources": [0]},
        ], "gaps": []}))
        result = answer_question("Pergunta?", FakeIndex((FakeHit(),)), object(), chat)
        self.assertEqual([claim.text for claim in result.claims], ["Afirmação citada"])
        self.assertTrue(any("referências válidas" in gap for gap in result.gaps))

    def test_invalid_structured_output_abstains_with_explicit_gap(self):
        for raw in ('{"claims":[],"claims":[],"gaps":[]}', '{"claims":[],"gaps":[]}'):
            result = answer_question("Pergunta?", FakeIndex((FakeHit(),)), object(), FakeChat(raw))
            self.assertEqual(result.claims, ())
            self.assertEqual(result.status, "not_found")
            self.assertTrue(any("resposta estruturada válida" in gap for gap in result.gaps))


if __name__ == "__main__":
    unittest.main()
