"""Offline behavioral checks for the shared value-object contracts."""
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
import hashlib
import unittest

from nexus.core.models import (
    BundleStatus, ClaimStatus, Conflict, EvidenceBundle, EvidenceSpan, KnowledgeGap,
    Obligation, ObligationStatus, Origin, ProcessCandidate, Relation, RelationType,
    RetrievalBudget, RetrievalRequest, RetrievalTrace, Step, SupportGroup,
)


def span(text="válido", evidence_id="ev-1"):
    return EvidenceSpan(evidence_id, "doc-rev-1", 0, len(text), hashlib.sha256(text.encode("utf-8")).hexdigest())


def budget(**changes):
    values = dict(max_tokens=128, max_candidates=10, max_graph_hops=2, max_iterations=3, max_latency_ms=1000, max_fanout=5)
    values.update(changes)
    return RetrievalBudget(**values)


def relation(**changes):
    values = dict(relation_id="r1", tenant_id="tenant-a", source_id="create", target_id="approval", relation_type=RelationType.REQUIRES, origin=Origin.EXPLICIT, status=ClaimStatus.CANDIDATE, support=(SupportGroup(("ev-1",)),))
    values.update(changes)
    return Relation(**values)


def bundle(**changes):
    values = dict(query="Como criar acesso?", snapshot_id="snapshot-1", status=BundleStatus.PARTIAL, process_candidates=(), evidence=(span(),), obligations=(), conflicts=(), missing_information=(), trace=RetrievalTrace("no_progress"))
    values.update(changes)
    return EvidenceBundle(**values)


class EvidenceContracts(unittest.TestCase):
    def test_unicode_offsets_use_codepoints_not_utf8_bytes(self):
        source = "A café chegou"
        start, end = 2, 6
        evidence = EvidenceSpan("ev", "rev", start, end, hashlib.sha256(source[start:end].encode("utf-8")).hexdigest())
        self.assertEqual(source[evidence.start:evidence.end], "café")
        self.assertEqual(len(source[evidence.start:evidence.end]), 4)
        self.assertEqual(len(source[evidence.start:evidence.end].encode("utf-8")), 5)

    def test_invalid_span_and_digest_rejected(self):
        for start, end, digest in ((-1, 1, "a" * 64), (1, 1, "a" * 64), (2, 1, "a" * 64), (0, 1, "BAD"), (True, 2, "a" * 64)):
            with self.subTest(start=start, end=end, digest=digest):
                with self.assertRaises(ValueError):
                    EvidenceSpan("ev", "rev", start, end, digest)

    def test_support_groups_are_nonempty_immutable_and_unique(self):
        for ids in ((), ("ev-1", "ev-1"), ("",), ["ev-1"]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                SupportGroup(ids)
        first = SupportGroup(("ev-1", "ev-2"))
        second = SupportGroup(("ev-3",))
        self.assertEqual(relation(support=(first, second)).support, (first, second))

    def test_values_are_immutable(self):
        evidence = span()
        with self.assertRaises(FrozenInstanceError):
            evidence.start = 10
        with self.assertRaises(ValueError):
            Obligation("o", "x", ObligationStatus.UNKNOWN, evidence_ids=["ev-1"])


class ProcessContracts(unittest.TestCase):
    def test_dependency_directions_preserved_without_inventing_order(self):
        steps = (Step("employment", "p", "validate employment"), Step("approval", "p", "approve"), Step("create", "p", "create account"))
        relations = (relation(relation_id="r1", target_id="employment"), relation(relation_id="r2", target_id="approval"))
        process = ProcessCandidate("p", "Account access", steps, relations)
        self.assertEqual({(r.source_id, r.target_id) for r in process.relations}, {("create", "employment"), ("create", "approval")})
        self.assertTrue(all(r.relation_type is RelationType.REQUIRES for r in process.relations))

    def test_unsupported_validated_relation_rejected_but_candidate_allowed(self):
        self.assertEqual(relation(support=()).status, ClaimStatus.CANDIDATE)
        with self.assertRaises(ValueError):
            relation(status=ClaimStatus.VALIDATED, support=())

    def test_process_rejects_duplicate_steps_and_foreign_steps(self):
        step = Step("s", "p", "do something")
        with self.assertRaises(ValueError):
            ProcessCandidate("p", "Process", (step, step))
        with self.assertRaises(ValueError):
            ProcessCandidate("other", "Process", (step,))

    def test_invalid_enums_are_not_accepted_as_strings(self):
        with self.assertRaises(ValueError):
            relation(relation_type="REQUIRES")


class RequestAndBudgetContracts(unittest.TestCase):
    def test_zero_budget_is_valid(self):
        request = RetrievalRequest("test", budget(max_iterations=0, max_tokens=0, max_latency_ms=0))
        self.assertEqual(request.budget.max_iterations, 0)

    def test_negative_and_boolean_budget_are_invalid(self):
        for name in ("max_tokens", "max_candidates", "max_graph_hops", "max_iterations", "max_latency_ms", "max_fanout"):
            for invalid in (-1, True, 1.5):
                with self.subTest(name=name, invalid=invalid), self.assertRaises(ValueError):
                    budget(**{name: invalid})

    def test_temporal_query_requires_utc_aware_datetime(self):
        for value in (datetime(2025, 1, 1), datetime(2025, 1, 1, tzinfo=timezone(timedelta(hours=-3)))):
            with self.subTest(value=value), self.assertRaises(ValueError):
                RetrievalRequest("q", budget(), as_of=value)
        request = RetrievalRequest("q", budget(), as_of=datetime(2025, 1, 1, tzinfo=timezone.utc))
        self.assertIsNotNone(request.as_of)

    def test_blank_query_and_snapshot_rejected(self):
        with self.assertRaises(ValueError):
            RetrievalRequest("  ", budget())
        with self.assertRaises(ValueError):
            RetrievalRequest("q", budget(), snapshot_id="")


class BundleContracts(unittest.TestCase):
    def test_partial_bundle_may_express_unknown_or_conflict(self):
        obligation = Obligation("o", "MFA policy", ObligationStatus.UNKNOWN)
        result = bundle(obligations=(obligation,), missing_information=(KnowledgeGap("MFA policy not found", "o"),))
        self.assertEqual(result.status, BundleStatus.PARTIAL)

    def test_sufficiency_is_relative_to_identified_supported_obligations(self):
        obligation = Obligation("o", "approval requirement", ObligationStatus.SUPPORTED, evidence_ids=("ev-1",))
        result = bundle(status=BundleStatus.SUFFICIENT, obligations=(obligation,))
        self.assertEqual(result.status, BundleStatus.SUFFICIENT)
        for overrides in (dict(obligations=()), dict(obligations=(Obligation("x", "unknown", ObligationStatus.UNKNOWN),)), dict(obligations=(obligation,), missing_information=(KnowledgeGap("other"),))):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                bundle(status=BundleStatus.SUFFICIENT, **overrides)

    def test_evidence_references_must_be_in_bundle(self):
        supported = Obligation("o", "approval", ObligationStatus.SUPPORTED, evidence_ids=("missing",))
        with self.assertRaises(ValueError):
            bundle(obligations=(supported,))
        conflicting = Conflict("conflict", ("missing",))
        with self.assertRaises(ValueError):
            bundle(conflicts=(conflicting,))
        process = ProcessCandidate("p", "name", relations=(relation(support=(SupportGroup(("missing",)),)),))
        with self.assertRaises(ValueError):
            bundle(process_candidates=(process,))

    def test_no_supported_obligation_without_evidence_or_inapplicable_without_reason(self):
        with self.assertRaises(ValueError):
            Obligation("o", "approval", ObligationStatus.SUPPORTED)
        with self.assertRaises(ValueError):
            Obligation("o", "approval", ObligationStatus.NOT_APPLICABLE)

    def test_duplicate_evidence_ids_rejected(self):
        with self.assertRaises(ValueError):
            bundle(evidence=(span(), span()))


if __name__ == "__main__":
    unittest.main()
