import hashlib
import threading
import unittest
from dataclasses import replace
from unittest.mock import patch

from nexus.core.documents import DocumentRevision, verify_evidence_span
from nexus.ingestion import parse_utf8
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        text = "Revisão sintética."
        revision = DocumentRevision("a", "d", "r", "local://r", hashlib.sha256(text.encode()).hexdigest(), "old")
        self.snapshot = ImmutableSnapshot("a", (SnapshotRecord(revision, text),))
        self.span = parse_utf8(text.encode(), revision_id="r").chunks[0].evidence
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("a", "alice", "old")
        self.authority.grant("a", "alice", "new")
        self.authority.set_scope("a", "d", "new")
        self.session = self.authority.issue_session("a", "alice", "recipient")

    def test_commit_binds_recipient_and_checks_integrity(self):
        number = self.authority.commit_evidence(self.session, self.span, snapshot_id=self.snapshot.snapshot_id)
        item = self.authority.inspect_internal_outbox()[0]
        self.assertEqual((number, item.recipient, item.quote), (1, "recipient", "Revisão sintética."))
        with self.assertRaises(ValueError):
            self.authority.commit_evidence(self.session, replace(self.span, quote_sha256="0" * 64), snapshot_id=self.snapshot.snapshot_id)
        self.assertEqual(len(self.authority.inspect_internal_outbox()), 1)

    def test_batch_commits_all_spans_or_none(self):
        parsed = parse_utf8("Revisão sintética.".encode(), revision_id="r", max_chunk_chars=8)
        spans = tuple(chunk.evidence for chunk in parsed.chunks)
        self.assertGreaterEqual(len(spans), 2)
        bad = (*spans[:-1], replace(spans[-1], quote_sha256="0" * 64))
        with self.assertRaises(ValueError):
            self.authority.commit_evidence_batch(self.session, bad, snapshot_id=self.snapshot.snapshot_id)
        self.assertEqual(self.authority.inspect_internal_outbox(), ())
        sequences = self.authority.commit_evidence_batch(self.session, spans, snapshot_id=self.snapshot.snapshot_id)
        entries = self.authority.inspect_internal_outbox()
        self.assertEqual(sequences, tuple(range(1, len(spans) + 1)))
        self.assertEqual(tuple(entry.span for entry in entries), spans)
        self.assertTrue(all(entry.recipient == "recipient" for entry in entries))
        with self.assertRaises(ValueError):
            self.authority.commit_evidence_batch(self.session, (spans[0], spans[0]), snapshot_id=self.snapshot.snapshot_id)
        self.assertEqual(len(self.authority.inspect_internal_outbox()), len(spans))

    def test_batch_rejects_restricted_source_without_partial_commit(self):
        other_text = "Conteúdo restrito."
        other = DocumentRevision("a", "d2", "r2", "local://r2", hashlib.sha256(other_text.encode()).hexdigest(), "secret")
        snapshot = ImmutableSnapshot("a", (*self.snapshot.records, SnapshotRecord(other, other_text)))
        authority = MemoryEvidenceAuthority(snapshot)
        authority.grant("a", "alice", "old")
        authority.set_scope("a", "d", "old")
        authority.set_scope("a", "d2", "secret")
        session = authority.issue_session("a", "alice", "recipient")
        restricted = parse_utf8(other_text.encode(), revision_id="r2").chunks[0].evidence
        with self.assertRaises(PermissionError):
            authority.commit_evidence_batch(session, (self.span, restricted), snapshot_id=snapshot.snapshot_id)
        self.assertEqual(authority.inspect_internal_outbox(), ())
        authority.revoke("a", "alice", "old")
        with self.assertRaises(PermissionError):
            authority.commit_evidence_batch(session, (self.span,), snapshot_id=snapshot.snapshot_id)
        self.assertEqual(authority.inspect_internal_outbox(), ())

    def test_revoke_remove_aba_foreign_and_tenant_fail_closed(self):
        self.authority.set_scope("a", "d", "old")
        self.authority.set_scope("a", "d", "new")
        with self.assertRaises(PermissionError):
            self.authority.commit_evidence(self.session, self.span, snapshot_id=self.snapshot.snapshot_id)
        session = self.authority.issue_session("a", "alice", "recipient")
        self.authority.revoke("a", "alice", "old")
        with self.assertRaises(PermissionError):
            self.authority.commit_evidence(session, self.span, snapshot_id=self.snapshot.snapshot_id)
        session = self.authority.issue_session("b", "alice", "recipient")
        with self.assertRaises(PermissionError):
            self.authority.commit_evidence(session, self.span, snapshot_id=self.snapshot.snapshot_id)
        other = MemoryEvidenceAuthority(self.snapshot)
        with self.assertRaises(PermissionError):
            other.commit_evidence(self.session, self.span, snapshot_id=self.snapshot.snapshot_id)
        self.authority.remove_source("a", "d")
        session = self.authority.issue_session("a", "alice", "recipient")
        with self.assertRaises(PermissionError):
            self.authority.commit_evidence(session, self.span, snapshot_id=self.snapshot.snapshot_id)
        self.assertEqual(self.authority.inspect_internal_outbox(), ())

    def test_batch_and_revocation_serialize_without_partial_outbox(self):
        spans = tuple(chunk.evidence for chunk in parse_utf8(
            "Revisão sintética.".encode(), revision_id="r", max_chunk_chars=8).chunks)
        entered, proceed, revoke_attempted = threading.Event(), threading.Event(), threading.Event()
        errors = []
        def controlled_verify(revision, text, span):
            if not entered.is_set():
                entered.set()
                if not proceed.wait(5):
                    raise AssertionError("test timeout")
            return verify_evidence_span(revision, text, span)
        def commit():
            try:
                self.authority.commit_evidence_batch(self.session, spans, snapshot_id=self.snapshot.snapshot_id)
            except Exception as exc:
                errors.append(exc)
        def revoke():
            revoke_attempted.set()
            self.authority.revoke("a", "alice", "new")
        with patch("nexus.security.transactional.verify_evidence_span", side_effect=controlled_verify):
            writer = threading.Thread(target=commit)
            writer.start()
            self.assertTrue(entered.wait(5))
            revoker = threading.Thread(target=revoke)
            revoker.start()
            self.assertTrue(revoke_attempted.wait(5))
            proceed.set()
            writer.join(5)
            revoker.join(5)
        self.assertFalse(writer.is_alive() or revoker.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(tuple(entry.span for entry in self.authority.inspect_internal_outbox()), spans)
        with self.assertRaises(PermissionError):
            self.authority.commit_evidence_batch(self.session, spans, snapshot_id=self.snapshot.snapshot_id)

    def test_commit_and_revoke_are_serialized(self):
        entered, proceed, revoke_attempted = threading.Event(), threading.Event(), threading.Event()
        errors = []
        def controlled_verify(revision, text, span):
            entered.set()
            if not proceed.wait(5):
                raise AssertionError("test timeout")
            return verify_evidence_span(revision, text, span)
        def commit():
            try:
                self.authority.commit_evidence(self.session, self.span, snapshot_id=self.snapshot.snapshot_id)
            except Exception as exc:
                errors.append(exc)
        def revoke():
            revoke_attempted.set()
            self.authority.revoke("a", "alice", "new")
        with patch("nexus.security.transactional.verify_evidence_span", side_effect=controlled_verify):
            first = threading.Thread(target=commit)
            first.start()
            self.assertTrue(entered.wait(5))
            second = threading.Thread(target=revoke)
            second.start()
            self.assertTrue(revoke_attempted.wait(5))
            proceed.set()
            first.join(5)
            second.join(5)
        self.assertFalse(first.is_alive() or second.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(self.authority.inspect_internal_outbox()), 1)
        with self.assertRaises(PermissionError):
            self.authority.commit_evidence(self.session, self.span, snapshot_id=self.snapshot.snapshot_id)


if __name__ == "__main__":
    unittest.main()
