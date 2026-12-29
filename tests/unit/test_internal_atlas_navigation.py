import hashlib
import unittest
from unittest.mock import patch

from nexus.atlas.graph import build_candidate_graph
from nexus.atlas.aliases import AliasReview
from nexus.ingestion.text import parse_utf8
from nexus.core.documents import DocumentRevision
from nexus.core.budget import BudgetExhausted, CumulativeBudget
from nexus.core.models import RetrievalBudget
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


def record(name, text, scope):
    return SnapshotRecord(DocumentRevision("t", name, name, "local://" + name,
                          hashlib.sha256(text.encode()).hexdigest(), scope), text)


class InternalAtlasNavigationTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (
            record("a", "A requer B. B requer C. C requer A.", "public"),
            record("b", "C requer segredo. segredo requer D.", "secret"),
            record("c", "D requer F.", "public"),
        ))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        for name, scope in (("a", "public"), ("b", "secret"), ("c", "public")):
            self.authority.set_scope("t", name, scope)
        self.session = self.authority.issue_session("t", "alice", "host")

    def expand(self, seeds=("A",), **kwargs):
        return self.authority.expand_atlas_internal(self.session, seeds,
                                                    snapshot_id=self.snapshot.snapshot_id, **kwargs)

    def test_filter_precedes_graph_and_restricted_bridge_is_not_crossed(self):
        with patch("nexus.security.transactional.build_candidate_graph", wraps=build_candidate_graph) as builder:
            result = self.expand(("C",), max_hops=10)
        self.assertEqual({r.revision.document_id for r in builder.call_args.args[0].records}, {"a", "c"})
        self.assertEqual({edge.evidence.document_revision_id for edge in result.edges}, {"a"})
        self.assertNotIn("segredo", {node.text for node in result.graph._nodes})
        self.assertEqual(self.expand(("segredo",)).edges, ())
        self.assertNotEqual(result.graph.snapshot_id, self.snapshot.snapshot_id)

    def test_cycles_multiple_seeds_limits_and_exact_labels(self):
        self.assertEqual(len(self.expand(("A",), max_hops=10).edges), 3)
        self.assertEqual(len(self.expand(("A", "D"), max_hops=1).edges), 3)
        self.assertTrue(self.expand(("A",), max_hops=0).truncated)
        self.assertTrue(self.expand(("A",), max_edges=1).truncated)
        self.assertTrue(self.expand(("A",), max_relations=1).truncated)
        self.assertEqual(self.expand(("a",)).edges, ())
        for kwargs in ({"max_hops": True}, {"max_edges": 0}, {"max_hops": 11}):
            with self.assertRaises(ValueError):
                self.expand(**kwargs)

    def test_reclassification_and_change_during_build(self):
        self.authority.set_scope("t", "a", "secret")
        self.session = self.authority.issue_session("t", "alice", "host")
        self.assertEqual(self.expand().edges, ())
        self.authority.set_scope("t", "a", "public")
        self.session = self.authority.issue_session("t", "alice", "host")

        def change(*args, **kwargs):
            graph = build_candidate_graph(*args, **kwargs)
            self.authority.revoke("t", "alice", "public")
            self.authority.grant("t", "alice", "public")
            return graph
        with patch("nexus.security.transactional.build_candidate_graph", side_effect=change):
            with self.assertRaises(PermissionError):
                self.expand()
        with self.assertRaises(PermissionError):
            self.expand()

    def test_reviewed_alias_support_is_filtered_before_navigation(self):
        texts = (("a", "Acesso requer TI.", "public"),
                 ("b", "Tecnologia da Informação requer licença.", "public"),
                 ("review", "TI é abreviação de Tecnologia da Informação.", "public"),
                 ("hidden", "TI significa Tecnologia da Informação.", "secret"))
        snapshot = ImmutableSnapshot("t", tuple(record(name, text, scope) for name, text, scope in texts))
        authority = MemoryEvidenceAuthority(snapshot)
        authority.grant("t", "alice", "public")
        for name, _, scope in texts:
            authority.set_scope("t", name, scope)
        session = authority.issue_session("t", "alice", "host")
        review_span = parse_utf8(texts[2][1].encode(), revision_id="review").chunks[0].evidence
        decision = AliasReview("TI", "Tecnologia da Informação", "reviewer", True, review_span)
        result = authority.expand_atlas_internal(session, ("Acesso",), snapshot_id=snapshot.snapshot_id,
                                                 max_hops=2, alias_reviews=(decision,))
        self.assertEqual({edge.evidence.document_revision_id for edge in result.edges}, {"a", "b"})
        self.assertEqual(result.alias_evidence, (review_span,))
        hidden_span = parse_utf8(texts[3][1].encode(), revision_id="hidden").chunks[0].evidence
        hidden = AliasReview("TI", "Tecnologia da Informação", "reviewer", True, hidden_span)
        with self.assertRaises(PermissionError):
            authority.expand_atlas_internal(session, ("Acesso",), snapshot_id=snapshot.snapshot_id,
                                            alias_reviews=(hidden,))

    def test_shared_budget_limits_search_and_graph_without_partial_result(self):
        limits = RetrievalBudget(max_tokens=0, max_candidates=2, max_graph_hops=3,
                                 max_iterations=10, max_latency_ms=10000, max_fanout=10)
        budget = CumulativeBudget(limits)
        hits = self.authority.search_internal(self.session, "A", snapshot_id=self.snapshot.snapshot_id, budget=budget)
        self.assertEqual(len(hits), 1)
        with self.assertRaises(BudgetExhausted):
            self.expand(("A",), max_hops=3, budget=budget)
        self.assertEqual(budget.remaining("candidates"), 0)

    def test_graph_budget_enforces_actual_fanout_and_depth(self):
        for hops, fanout in ((3, 1), (1, 10)):
            limits = RetrievalBudget(max_tokens=0, max_candidates=20, max_graph_hops=hops,
                                     max_iterations=20, max_latency_ms=10000, max_fanout=fanout)
            with self.assertRaises(BudgetExhausted):
                self.expand(("A",), max_hops=3, budget=CumulativeBudget(limits))

    def test_deadline_after_graph_build_discards_expansion(self):
        now = [0.0]
        limits = RetrievalBudget(max_tokens=0, max_candidates=20, max_graph_hops=3,
                                 max_iterations=20, max_latency_ms=1000, max_fanout=10)
        budget = CumulativeBudget(limits, clock=lambda: now[0])
        def expire(*args, **kwargs):
            graph = build_candidate_graph(*args, **kwargs)
            now[0] = 2.0
            return graph
        with patch("nexus.security.transactional.build_candidate_graph", side_effect=expire):
            with self.assertRaises(BudgetExhausted):
                self.expand(("A",), budget=budget)

    def test_foreign_session_and_snapshot_denied(self):
        foreign = MemoryEvidenceAuthority(self.snapshot).issue_session("t", "alice", "host")
        for session, snapshot in ((foreign, self.snapshot.snapshot_id), (self.session, "wrong")):
            with self.assertRaises(PermissionError):
                self.authority.expand_atlas_internal(session, ("A",), snapshot_id=snapshot)


if __name__ == "__main__":
    unittest.main()
