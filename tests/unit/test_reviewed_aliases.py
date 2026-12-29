import hashlib
import unittest
from dataclasses import replace

from nexus.atlas.aliases import AliasResolutionStatus, AliasReview, ReviewedAliases
from nexus.atlas.graph import build_candidate_graph
from nexus.atlas.navigation import expand_internal
from nexus.core.documents import DocumentRevision
from nexus.ingestion.text import parse_utf8
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord


class ReviewedAliasesTests(unittest.TestCase):
    def setUp(self):
        self.text = "TI é uma sigla usada para Tecnologia da Informação."
        revision = DocumentRevision("tenant", "doc", "rev", "local://rev", hashlib.sha256(self.text.encode()).hexdigest(), "scope")
        self.snapshot = ImmutableSnapshot("tenant", (SnapshotRecord(revision, self.text),))
        self.span = parse_utf8(self.text.encode(), revision_id="rev").chunks[0].evidence
        self.review = AliasReview("TI", "Tecnologia da Informação", "reviewer", True, self.span)

    def test_explicit_review_resolves_only_exact_alias_with_evidence(self):
        registry = ReviewedAliases(self.snapshot, (self.review,))
        result = registry.resolve("TI")
        self.assertEqual((result.status, result.canonical), (AliasResolutionStatus.APPROVED, "Tecnologia da Informação"))
        self.assertEqual(result.evidence, (self.span,))
        self.assertEqual(registry.resolve("ti").status, AliasResolutionStatus.UNKNOWN)
        self.assertEqual((registry.tenant_id, registry.snapshot_id), ("tenant", self.snapshot.snapshot_id))

    def test_conflicting_reviews_are_not_merged(self):
        opposed = replace(self.review, accepted=False)
        result = ReviewedAliases(self.snapshot, (self.review, opposed)).resolve("TI")
        self.assertEqual((result.status, result.canonical), (AliasResolutionStatus.AMBIGUOUS, None))
        self.assertEqual(ReviewedAliases(self.snapshot, (opposed,)).resolve("TI").status, AliasResolutionStatus.REJECTED)

    def test_reviewed_alias_expands_graph_without_inventing_edges(self):
        text = "TI é uma sigla usada para Tecnologia da Informação.\nAcesso requer TI.\nTecnologia da Informação requer licença."
        revision = DocumentRevision("tenant", "doc", "rev2", "local://rev2", hashlib.sha256(text.encode()).hexdigest(), "scope")
        snapshot = ImmutableSnapshot("tenant", (SnapshotRecord(revision, text),))
        parsed = parse_utf8(text.encode(), revision_id="rev2")
        evidence = parsed.chunks[0].evidence
        review = AliasReview("TI", "Tecnologia da Informação", "reviewer", True, evidence)
        graph = build_candidate_graph(snapshot)
        plain = expand_internal(graph, ("Acesso",), max_hops=2)
        self.assertEqual(len(plain.edges), 1)
        result = expand_internal(graph, ("Acesso",), max_hops=2, aliases=ReviewedAliases(snapshot, (review,)))
        self.assertEqual(len(result.edges), 2)
        self.assertEqual(result.alias_evidence, (evidence,))
        self.assertTrue(all(edge.relation_type == "REQUIRES" for edge in result.edges))
        with self.assertRaises(ValueError):
            expand_internal(graph, ("Acesso",), aliases=ReviewedAliases(self.snapshot, (self.review,)))
        opposed = replace(review, accepted=False)
        ambiguous = expand_internal(graph, ("Acesso",), max_hops=2, aliases=ReviewedAliases(snapshot, (review, opposed)))
        self.assertEqual(len(ambiguous.edges), 1)
        self.assertEqual(ambiguous.alias_evidence, ())

    def test_unknown_revision_or_unverified_evidence_is_rejected(self):
        with self.assertRaises(ValueError):
            ReviewedAliases(self.snapshot, (replace(self.review, evidence=replace(self.span, quote_sha256="0" * 64)),))
        with self.assertRaises(ValueError):
            ReviewedAliases(self.snapshot, (replace(self.review, canonical="Termo inexistente"),))
        with self.assertRaises(ValueError):
            ReviewedAliases(self.snapshot, (replace(self.review, accepted=1),))


if __name__ == "__main__":
    unittest.main()
