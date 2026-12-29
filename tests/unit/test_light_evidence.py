"""LightRAG source mapping never invents evidence or crosses document IDs."""
import unittest

from nexus.atlas.light_evidence import resolve_chunk_evidence, resolve_chunk_sources, resolve_graph_sources
from nexus.ingestion.text import parse_utf8, verify_span


class LightEvidenceTests(unittest.TestCase):
    def test_exact_unicode_span_is_verified(self):
        parsed = parse_utf8("Introdução\nAção válida.\nFim".encode(), revision_id="r1")
        span = resolve_chunk_evidence(parsed, "Ação válida.")
        self.assertIsNotNone(span)
        self.assertEqual(parsed.text[span.start:span.end], "Ação válida.")
        self.assertTrue(verify_span(parsed, span))

    def test_ambiguous_missing_and_normalized_chunks_are_unresolved(self):
        parsed = parse_utf8(b"repeat repeat\r\nend", revision_id="r1")
        for chunk in ("repeat", "missing", "repeat repeat\nend", ""):
            self.assertIsNone(resolve_chunk_evidence(parsed, chunk))

    def test_source_id_is_required_and_cross_document_matching_is_forbidden(self):
        a = parse_utf8(b"alpha", revision_id="a")
        b = parse_utf8(b"beta", revision_id="b")
        chunks = {"ok": {"full_doc_id": "a", "content": "alpha"},
                  "wrong": {"full_doc_id": "b", "content": "alpha"},
                  "missing": {"content": "beta"},
                  "unknown": {"full_doc_id": "c", "content": "beta"}}
        mapped = resolve_chunk_sources(chunks, {"a": a, "b": b})
        self.assertEqual(mapped["ok"].document_revision_id, "a")
        self.assertIsNone(mapped["wrong"])
        self.assertIsNone(mapped["missing"])
        self.assertIsNone(mapped["unknown"])

    def test_graph_sources_preserve_missing_ids_and_deduplicate(self):
        doc = parse_utf8(b"source", revision_id="a")
        span = resolve_chunk_evidence(doc, "source")
        result = resolve_graph_sources("one<SEP>missing<SEP>one<SEP>unmapped", {"one": span, "unmapped": None})
        self.assertEqual(result.evidence, (span,))
        self.assertEqual(result.unresolved_chunk_ids, ("missing", "unmapped"))


if __name__ == "__main__":
    unittest.main()
