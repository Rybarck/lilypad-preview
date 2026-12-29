import hashlib
import unittest
from dataclasses import replace
from nexus.ingestion.text import parse_utf8, verify_span


class TextIngestionTests(unittest.TestCase):
    def test_exact_unicode_bom_crlf_and_offsets(self):
        text = "\ufeffAção 🚀\r\nsegundo e\u0301 parágrafo\nfinal"
        data = text.encode("utf-8")
        parsed = parse_utf8(data, revision_id="rev-1", max_chunk_chars=9)
        self.assertEqual(parsed.text, text)
        self.assertEqual(parsed.content_sha256, hashlib.sha256(data).hexdigest())
        self.assertEqual("".join(c.text for c in parsed.chunks), text)
        self.assertEqual(parsed.chunks[0].evidence.start, 0)
        for left, right in zip(parsed.chunks, parsed.chunks[1:]):
            self.assertEqual(left.evidence.end, right.evidence.start)
        for chunk in parsed.chunks:
            self.assertLessEqual(len(chunk.text), 9)
            self.assertEqual(chunk.text, text[chunk.evidence.start:chunk.evidence.end])
            self.assertTrue(verify_span(parsed, chunk.evidence))

    def test_deterministic_and_revision_specific(self):
        first = parse_utf8(b"abc def", revision_id="a", max_chunk_chars=3)
        self.assertEqual(first, parse_utf8(b"abc def", revision_id="a", max_chunk_chars=3))
        second = parse_utf8(b"abc def", revision_id="b", max_chunk_chars=3)
        self.assertNotEqual(first.chunks[0].evidence.evidence_id, second.chunks[0].evidence.evidence_id)
        self.assertFalse(verify_span(first, second.chunks[0].evidence))

    def test_invalid_span_digest_and_bounds(self):
        parsed = parse_utf8(b"hello", revision_id="one")
        span = parsed.chunks[0].evidence
        self.assertFalse(verify_span(parsed, replace(span, quote_sha256="0" * 64)))
        self.assertFalse(verify_span(parsed, replace(span, end=6)))
        self.assertFalse(verify_span(parsed, replace(span, document_revision_id="other")))

    def test_empty_long_word_and_whitespace(self):
        self.assertEqual(parse_utf8(b"", revision_id="r").chunks, ())
        for value in ("abcdefgh", " \r\n    \n"):
            parsed = parse_utf8(value.encode(), revision_id="r", max_chunk_chars=2)
            self.assertEqual("".join(c.text for c in parsed.chunks), value)
            self.assertTrue(all(0 < len(c.text) <= 2 for c in parsed.chunks))

    def test_input_limits(self):
        with self.assertRaises(UnicodeDecodeError):
            parse_utf8(b"\xff", revision_id="r")
        with self.assertRaises(ValueError):
            parse_utf8(b"abc", revision_id="r", max_bytes=2)
        for kw in ({"max_bytes": True}, {"max_chunk_chars": 0}, {"max_chunks": 0},
                   {"max_chunks": True}, {"revision_id": " "}):
            args = {"revision_id": "r"} | kw
            with self.assertRaises(ValueError):
                parse_utf8(b"x", **args)
        with self.assertRaises(TypeError):
            parse_utf8("x", revision_id="r")

    def test_chunk_limit_rejects_fragmented_input_without_partial_result(self):
        data = b"a\nb\nc\n"
        with self.assertRaisesRegex(ValueError, "max_chunks"):
            parse_utf8(data, revision_id="r", max_chunk_chars=2, max_chunks=2)
        parsed = parse_utf8(data, revision_id="r", max_chunk_chars=2, max_chunks=3)
        self.assertEqual(len(parsed.chunks), 3)
        self.assertEqual(b"".join(c.text.encode() for c in parsed.chunks), data)
        self.assertTrue(all(verify_span(parsed, c.evidence) for c in parsed.chunks))


if __name__ == "__main__":
    unittest.main()
