import unittest
from nexus.core.documents import DocumentRevision, verify_evidence_span
from nexus.ingestion.text import parse_utf8

class IngestionRevisionIntegrationTests(unittest.TestCase):
    def test_all_chunks_verify_against_revision_and_changed_text_fails(self):
        parsed = parse_utf8('Política 🚀\r\nExige aprovação.'.encode('utf-8'), revision_id='revision-1', max_chunk_chars=9)
        revision = DocumentRevision('tenant-1', 'document-1', parsed.revision_id, 'synthetic:example', parsed.content_sha256, 'scope-1')
        for chunk in parsed.chunks:
            self.assertEqual(verify_evidence_span(revision, parsed.text, chunk.evidence), chunk.text)
            with self.assertRaises(ValueError):
                verify_evidence_span(revision, parsed.text + 'x', chunk.evidence)
