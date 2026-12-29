import json
import unittest
from dataclasses import replace

from nexus.ai.extraction import extract_candidates, MAX_INPUT_CHARS
from nexus.ingestion.text import parse_utf8, verify_span


class FakeProvider:
    """Contract test double; no model inference is exercised."""
    def __init__(self, response):
        self.response = response
        self.calls = []

    def chat(self, messages, *, json_schema=None):
        self.calls.append((messages, json_schema))
        return self.response if isinstance(self.response, str) else json.dumps(self.response, ensure_ascii=False)


def valid_response():
    quote = "Para liberar a conta, o gestor deve aprovar."
    return {"entities": [
        {"id": "e1", "name": "liberar a conta", "type": "step", "origin": "explicit", "quote": quote},
        {"id": "e2", "name": "aprovação do gestor", "type": "step", "origin": "inferred", "quote": quote}],
        "relations": [{"id": "r1", "source_id": "e1", "target_id": "e2", "type": "REQUIRES",
                       "origin": "inferred", "quote": quote}]}


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.text = "Título\r\nPara liberar a conta, o gestor deve aprovar.\n"
        self.parsed = parse_utf8(self.text.encode(), revision_id="rev")

    def test_candidates_have_verifiable_unicode_spans_and_declared_origins(self):
        provider = FakeProvider(valid_response())
        result = extract_candidates(self.parsed, provider)
        self.assertEqual(len(result.entities), 2)
        self.assertEqual(result.relations[0].origin, "inferred")
        for item in (*result.entities, *result.relations):
            self.assertTrue(verify_span(self.parsed, item.evidence))
            self.assertEqual(self.text[item.evidence.start:item.evidence.end],
                             "Para liberar a conta, o gestor deve aprovar.")
        self.assertIn("untrusted data", provider.calls[0][0][0]["content"])
        self.assertEqual(json.loads(provider.calls[0][0][1]["content"])["document"], self.text)
        self.assertIsNotNone(provider.calls[0][1])

    def test_rejects_missing_or_ambiguous_quotes(self):
        for quote in ("inexistente", "a"):
            response = valid_response()
            response["entities"][0]["quote"] = quote
            with self.assertRaises(ValueError):
                extract_candidates(self.parsed, FakeProvider(response))

    def test_rejects_broken_references_and_extra_fields(self):
        response = valid_response()
        response["relations"][0]["target_id"] = "unknown"
        with self.assertRaises(ValueError):
            extract_candidates(self.parsed, FakeProvider(response))
        response = valid_response()
        response["entities"][0]["surprise"] = True
        with self.assertRaises(ValueError):
            extract_candidates(self.parsed, FakeProvider(response))

    def test_rejects_duplicate_keys_and_invalid_source_before_provider(self):
        with self.assertRaises(ValueError):
            extract_candidates(self.parsed, FakeProvider('{"entities": [], "entities": [], "relations": []}'))
        provider = FakeProvider(valid_response())
        for invalid in (replace(self.parsed, content_sha256="0" * 64),
                        parse_utf8(("x" * (MAX_INPUT_CHARS + 1)).encode(), revision_id="r")):
            with self.assertRaises(ValueError):
                extract_candidates(invalid, provider)
        self.assertEqual(provider.calls, [])

    def test_empty_source_skips_provider(self):
        provider = FakeProvider(valid_response())
        result = extract_candidates(parse_utf8(b" ", revision_id="r"), provider)
        self.assertEqual((result.entities, result.relations), ((), ()))
        self.assertEqual(provider.calls, [])


if __name__ == "__main__":
    unittest.main()
