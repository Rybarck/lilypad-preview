import hashlib
import unittest
from dataclasses import replace
from unittest.mock import patch

from nexus.core.documents import DocumentRevision
from nexus.ingestion import parse_utf8
from nexus.security.memory import MemoryAuthorizationPolicy
from nexus.security.sources import MemorySourceRegistry
from nexus.storage.authorized import AuthorizedSnapshotReader
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


def record(tenant, revision_id, scope, text):
    revision = DocumentRevision(tenant, revision_id, revision_id, "local://source", hashlib.sha256(text.encode()).hexdigest(), scope)
    return SnapshotRecord(revision, text)


class AuthorizedSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.policy = MemoryAuthorizationPolicy()
        self.snapshot = ImmutableSnapshot("tenant-a", (record("tenant-a", "r1", "public", "Ação pública."),
                                                       record("tenant-a", "r2", "private", "Segredo.")))
        self.policy.grant("tenant-a", "alice", "public")
        self.session = self.policy.issue_session("tenant-a", "alice")
        self.sources = MemorySourceRegistry()
        self.sources.set_scope("tenant-a", "r1", "public")
        self.sources.set_scope("tenant-a", "r2", "private")
        self.reader = AuthorizedSnapshotReader(self.snapshot, self.policy, self.sources)

    def test_authorized_span_and_corruption(self):
        span = parse_utf8("Ação pública.".encode(), revision_id="r1").chunks[0].evidence
        self.assertEqual(self.reader.read_span(span, session=self.session, snapshot_id=self.snapshot.snapshot_id), "Ação pública.")
        with self.assertRaisesRegex(ValueError, "invalid evidence"):
            self.reader.read_span(replace(span, quote_sha256="0" * 64), session=self.session, snapshot_id=self.snapshot.snapshot_id)

    def test_inaccessible_missing_and_wrong_snapshot_are_indistinguishable(self):
        secret = parse_utf8(b"Segredo.", revision_id="r2").chunks[0].evidence
        missing = replace(secret, document_revision_id="missing")
        for span, snapshot_id in ((secret, self.snapshot.snapshot_id), (missing, self.snapshot.snapshot_id), (secret, "other")):
            with self.assertRaisesRegex(PermissionError, "^access denied$"):
                self.reader.read_span(span, session=self.session, snapshot_id=snapshot_id)

    def test_tenant_snapshot_namespace_and_revocation(self):
        span = parse_utf8("Ação pública.".encode(), revision_id="r1").chunks[0].evidence
        other = self.policy.issue_session("tenant-b", "alice")
        with self.assertRaises(PermissionError):
            self.reader.read_span(span, session=other, snapshot_id=self.snapshot.snapshot_id)
        self.policy.revoke("tenant-a", "alice", "public")
        with self.assertRaises(PermissionError):
            self.reader.read_span(span, session=self.session, snapshot_id=self.snapshot.snapshot_id)

    def test_same_revision_id_from_another_tenant_does_not_grant_access(self):
        foreign = ImmutableSnapshot("tenant-b", (record("tenant-b", "r1", "public", "Ação pública."),))
        foreign_reader = AuthorizedSnapshotReader(foreign, self.policy, self.sources)
        span = parse_utf8("Ação pública.".encode(), revision_id="r1").chunks[0].evidence
        with self.assertRaises(PermissionError):
            foreign_reader.read_span(span, session=self.session, snapshot_id=foreign.snapshot_id)

    def test_revocation_during_verification_discards_result(self):
        span = parse_utf8("Ação pública.".encode(), revision_id="r1").chunks[0].evidence
        from nexus.core.documents import verify_evidence_span

        def revoke_during_verification(revision, text, evidence):
            quote = verify_evidence_span(revision, text, evidence)
            self.policy.revoke("tenant-a", "alice", "public")
            return quote

        with patch("nexus.storage.authorized.verify_evidence_span", side_effect=revoke_during_verification):
            with self.assertRaises(PermissionError):
                self.reader.read_span(span, session=self.session, snapshot_id=self.snapshot.snapshot_id)

    def test_reclassification_and_removal_override_snapshot_scope(self):
        span = parse_utf8("Ação pública.".encode(), revision_id="r1").chunks[0].evidence
        self.sources.set_scope("tenant-a", "r1", "restricted")
        with self.assertRaises(PermissionError):
            self.reader.read_span(span, session=self.session, snapshot_id=self.snapshot.snapshot_id)
        self.policy.grant("tenant-a", "alice", "restricted")
        session = self.policy.issue_session("tenant-a", "alice")
        self.assertEqual(self.reader.read_span(span, session=session, snapshot_id=self.snapshot.snapshot_id), "Ação pública.")
        self.sources.remove("tenant-a", "r1")
        with self.assertRaises(PermissionError):
            self.reader.read_span(span, session=session, snapshot_id=self.snapshot.snapshot_id)

    def test_aba_reclassification_during_read_discards_result(self):
        span = parse_utf8("Ação pública.".encode(), revision_id="r1").chunks[0].evidence
        from nexus.core.documents import verify_evidence_span
        def reclassify(revision, text, evidence):
            quote = verify_evidence_span(revision, text, evidence)
            self.sources.set_scope("tenant-a", "r1", "restricted")
            self.sources.set_scope("tenant-a", "r1", "public")
            return quote
        with patch("nexus.storage.authorized.verify_evidence_span", side_effect=reclassify):
            with self.assertRaises(PermissionError):
                self.reader.read_span(span, session=self.session, snapshot_id=self.snapshot.snapshot_id)

    def test_relaxed_current_scope_does_not_bypass_historical_scope(self):
        span = parse_utf8(b"Segredo.", revision_id="r2").chunks[0].evidence
        self.sources.set_scope("tenant-a", "r2", "public")
        with self.assertRaises(PermissionError):
            self.reader.read_span(span, session=self.session, snapshot_id=self.snapshot.snapshot_id)


if __name__ == "__main__":
    unittest.main()
