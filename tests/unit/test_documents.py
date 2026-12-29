import hashlib
import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone

from nexus.core.documents import DocumentRevision, verify_evidence_span
from nexus.core.models import EvidenceSpan


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class DocumentRevisionTests(unittest.TestCase):
    def setUp(self):
        self.text = "Ação: aprovar. 🔐"
        self.doc = DocumentRevision("tenant-a", "doc-a", "revision-a", "file:///a", digest(self.text), "scope-a")
        self.span = EvidenceSpan("ev-a", "revision-a", 0, 4, digest("Ação"))

    def test_unicode_span_and_full_text(self):
        self.assertEqual(verify_evidence_span(self.doc, self.text, self.span), "Ação")

    def test_document_and_quote_integrity(self):
        with self.assertRaises(ValueError):
            verify_evidence_span(self.doc, self.text + "!", self.span)
        with self.assertRaises(ValueError):
            verify_evidence_span(self.doc, self.text, replace(self.span, quote_sha256=digest("acao")))
        with self.assertRaises(ValueError):
            verify_evidence_span(self.doc, self.text, replace(self.span, end=len(self.text) + 1))
        with self.assertRaises(ValueError):
            verify_evidence_span(self.doc, self.text, replace(self.span, document_revision_id="other"))

    def test_rejects_missing_security_metadata_and_invalid_hash(self):
        for field in ("tenant_id", "document_id", "revision_id", "source_uri", "access_scope_id"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                replace(self.doc, **{field: ""})
        with self.assertRaises(ValueError):
            replace(self.doc, extracted_text_sha256="x")

    def test_time_interval_requires_utc_and_strict_order(self):
        when = datetime(2026, 1, 1, tzinfo=timezone.utc)
        with self.assertRaises(ValueError):
            replace(self.doc, effective_from=when, effective_to=when)
        with self.assertRaises(ValueError):
            replace(self.doc, effective_from=datetime(2026, 1, 1))

    def test_immutable_and_invalid_unicode(self):
        with self.assertRaises(FrozenInstanceError):
            self.doc.revision_id = "changed"
        with self.assertRaises(ValueError):
            self.doc.verify_text("\ud800")


if __name__ == "__main__":
    unittest.main()
