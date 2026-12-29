import threading
import unittest
from dataclasses import replace
from unittest.mock import patch

from nexus.core.documents import verify_evidence_span
from nexus.core.models import BundleStatus, EvidenceBundle, RetrievalBudget, RetrievalRequest, RetrievalTrace
from nexus.ingestion.text import parse_utf8
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot
from tests.unit.test_internal_procedural_retrieval import record


class LocalDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (record("a", "Acesso requer aprovação.", "public"),
                                                record("b", "Segredo requer chave.", "secret")))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        self.authority.set_scope("t", "a", "public")
        self.authority.set_scope("t", "b", "secret")
        self.recipient = self.authority.create_local_recipient("t", "alice")
        self.session = self.authority.issue_local_delivery_session(self.recipient)
        self.span = parse_utf8("Acesso requer aprovação.".encode(), revision_id="a").chunks[0].evidence
        self.bundle = EvidenceBundle("acesso", self.snapshot.snapshot_id, BundleStatus.PARTIAL, (),
                                     (self.span,), (), (), (), RetrievalTrace("completed"))

    def test_commit_is_received_immediately_by_bound_capability(self):
        other = self.authority.create_local_recipient("t", "alice")
        self.authority.deliver_local_bundle(self.session, self.bundle)
        delivery, = self.recipient.received()
        self.assertEqual(delivery.bundle, self.bundle)
        self.assertEqual(delivery.evidence[0].quote, "Acesso requer aprovação.")
        self.assertEqual(other.received(), ())
        self.authority.revoke("t", "alice", "public")
        self.assertEqual(len(self.recipient.received()), 1)  # prior disclosure cannot be retracted
        with self.assertRaises(PermissionError):
            self.authority.deliver_local_bundle(self.session, self.bundle)

    def test_real_internal_retrieval_can_be_delivered_locally(self):
        request = RetrievalRequest("Acesso", RetrievalBudget(0, 100, 2, 20, 10000, 20),
                                   snapshot_id=self.snapshot.snapshot_id)
        bundle = retrieve_internal_bundle(self.authority, self.session, request)
        self.authority.deliver_local_bundle(self.session, bundle)
        delivery, = self.recipient.received()
        self.assertTrue(delivery.bundle.process_candidates)
        self.assertTrue(all(item.span.document_revision_id == "a" for item in delivery.evidence))

    def test_unbound_foreign_and_restricted_data_fail_without_disclosure(self):
        unbound = self.authority.issue_session("t", "alice", "unbound")
        with self.assertRaises(PermissionError):
            self.authority.deliver_local_bundle(unbound, self.bundle)
        restricted = parse_utf8("Segredo requer chave.".encode(), revision_id="b").chunks[0].evidence
        with self.assertRaises(PermissionError):
            self.authority.deliver_local_bundle(self.session, replace(self.bundle, evidence=(self.span, restricted)))
        with self.assertRaises(ValueError):
            self.authority.deliver_local_bundle(self.session, replace(self.bundle, evidence=(replace(self.span, quote_sha256="0" * 64),)))
        foreign = MemoryEvidenceAuthority(self.snapshot).create_local_recipient("t", "alice")
        with self.assertRaises(PermissionError):
            self.authority.issue_local_delivery_session(foreign)
        self.assertEqual(self.recipient.received(), ())

    def test_delivery_and_revocation_serialize_on_same_lock(self):
        entered, proceed, attempted = threading.Event(), threading.Event(), threading.Event()
        failures = []
        def verify(revision, text, span):
            entered.set()
            if not proceed.wait(5):
                raise RuntimeError("test timeout")
            return verify_evidence_span(revision, text, span)
        def deliver():
            try:
                self.authority.deliver_local_bundle(self.session, self.bundle)
            except Exception as exc:
                failures.append(exc)
        def revoke():
            attempted.set()
            self.authority.revoke("t", "alice", "public")
        with patch("nexus.security.transactional.verify_evidence_span", side_effect=verify):
            writer = threading.Thread(target=deliver)
            writer.start()
            self.assertTrue(entered.wait(5))
            revoker = threading.Thread(target=revoke)
            revoker.start()
            self.assertTrue(attempted.wait(5))
            proceed.set()
            writer.join(5)
            revoker.join(5)
        self.assertFalse(writer.is_alive() or revoker.is_alive())
        self.assertEqual(failures, [])
        self.assertEqual(len(self.recipient.received()), 1)
        with self.assertRaises(PermissionError):
            self.authority.deliver_local_bundle(self.session, self.bundle)


if __name__ == "__main__":
    unittest.main()
