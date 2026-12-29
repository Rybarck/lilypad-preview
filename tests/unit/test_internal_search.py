import hashlib
import unittest
from unittest.mock import patch

from nexus.core.documents import DocumentRevision
from nexus.core.budget import BudgetExhausted, CumulativeBudget
from nexus.core.models import RetrievalBudget
from nexus.ingestion.text import parse_utf8
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


def record(document, text, scope):
    revision = DocumentRevision("tenant", document, document, "local://" + document,
                                hashlib.sha256(text.encode()).hexdigest(), scope)
    return SnapshotRecord(revision, text)


class InternalSearchTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("tenant", (record("a", "Acesso requer aprovação.", "public"),
                                                       record("b", "Acesso aprovação segredo.", "secret")))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("tenant", "alice", "public")
        self.authority.set_scope("tenant", "a", "public")
        self.authority.set_scope("tenant", "b", "secret")
        self.session = self.authority.issue_session("tenant", "alice", "recipient")

    def search(self, session=None, query="acesso aprovação"):
        return self.authority.search_internal(session or self.session, query, snapshot_id=self.snapshot.snapshot_id)

    def test_filter_before_parsing_and_top_k(self):
        with patch("nexus.security.transactional.parse_utf8", wraps=parse_utf8) as parser:
            hits = self.search()
        self.assertEqual(parser.call_count, 1)
        self.assertEqual(hits[0].span.document_revision_id, "a")
        self.assertEqual(hits[0].score, 2)
        self.assertEqual(hits[0].quote, "Acesso requer aprovação.")
        self.assertEqual(self.search(query="segredo"), ())

    def test_current_and_historical_grants_and_revocation(self):
        self.authority.set_scope("tenant", "a", "secret")
        session = self.authority.issue_session("tenant", "alice", "recipient")
        self.assertEqual(self.search(session), ())
        self.authority.grant("tenant", "alice", "secret")
        session = self.authority.issue_session("tenant", "alice", "recipient")
        self.assertEqual(len(self.search(session)), 2)
        self.authority.revoke("tenant", "alice", "public")
        with self.assertRaises(PermissionError):
            self.search(session)
        session = self.authority.issue_session("tenant", "alice", "recipient")
        self.assertEqual([h.span.document_revision_id for h in self.search(session)], ["b"])

    def test_change_during_scoring_discards_result(self):
        def revoke_during_parse(*args, **kwargs):
            self.authority.revoke("tenant", "alice", "public")
            self.authority.grant("tenant", "alice", "public")
            return parse_utf8(*args, **kwargs)
        with patch("nexus.security.transactional.parse_utf8", side_effect=revoke_during_parse):
            with self.assertRaises(PermissionError):
                self.search()

    def test_shared_budget_charges_only_authorized_chunks_across_searches(self):
        limits = RetrievalBudget(max_tokens=0, max_candidates=1, max_graph_hops=0,
                                 max_iterations=2, max_latency_ms=10000, max_fanout=0)
        budget = CumulativeBudget(limits)
        with patch("nexus.security.transactional.parse_utf8", wraps=parse_utf8) as parser:
            hits = self.authority.search_internal(self.session, "acesso", snapshot_id=self.snapshot.snapshot_id, budget=budget)
        self.assertEqual(len(hits), 1)
        self.assertEqual(parser.call_count, 1)
        self.assertEqual(budget.remaining("candidates"), 0)
        with self.assertRaises(BudgetExhausted):
            self.authority.search_internal(self.session, "acesso", snapshot_id=self.snapshot.snapshot_id, budget=budget)
        self.assertEqual(budget.remaining("iterations"), 0)

    def test_deadline_after_parser_discards_all_results(self):
        now = [0.0]
        limits = RetrievalBudget(max_tokens=0, max_candidates=10, max_graph_hops=0,
                                 max_iterations=1, max_latency_ms=1000, max_fanout=0)
        budget = CumulativeBudget(limits, clock=lambda: now[0])
        def expire_during_parse(*args, **kwargs):
            parsed = parse_utf8(*args, **kwargs)
            now[0] = 2.0
            return parsed
        with patch("nexus.security.transactional.parse_utf8", side_effect=expire_during_parse):
            with self.assertRaises(BudgetExhausted):
                self.authority.search_internal(self.session, "acesso", snapshot_id=self.snapshot.snapshot_id, budget=budget)

    def test_foreign_session_does_not_consume_budget(self):
        limits = RetrievalBudget(max_tokens=0, max_candidates=1, max_graph_hops=0,
                                 max_iterations=1, max_latency_ms=10000, max_fanout=0)
        budget = CumulativeBudget(limits)
        with self.assertRaises(PermissionError):
            self.authority.search_internal(object(), "acesso", snapshot_id=self.snapshot.snapshot_id, budget=budget)
        self.assertEqual(budget.remaining("iterations"), 1)
        self.assertEqual(budget.remaining("candidates"), 1)

    def test_invalid_session_snapshot_and_limits(self):
        foreign = MemoryEvidenceAuthority(self.snapshot).issue_session("tenant", "alice", "recipient")
        wrong_tenant = self.authority.issue_session("other", "alice", "recipient")
        for session, snapshot in ((foreign, self.snapshot.snapshot_id), (wrong_tenant, self.snapshot.snapshot_id),
                                  (self.session, "wrong")):
            with self.assertRaises(PermissionError):
                self.authority.search_internal(session, "acesso", snapshot_id=snapshot)
        large = ImmutableSnapshot("tenant", (record("large", "x" * 1001, "public"),))
        authority = MemoryEvidenceAuthority(large)
        authority.grant("tenant", "alice", "public")
        authority.set_scope("tenant", "large", "public")
        session = authority.issue_session("tenant", "alice", "recipient")
        with patch("nexus.security.transactional.MAX_SEARCH_CHUNKS", 1):
            with self.assertRaisesRegex(ValueError, "search chunk limit"):
                authority.search_internal(session, "x", snapshot_id=large.snapshot_id)
        with self.assertRaises(ValueError):
            self.authority.search_internal(self.session, "acesso", snapshot_id=self.snapshot.snapshot_id, limit=True)


if __name__ == "__main__":
    unittest.main()
