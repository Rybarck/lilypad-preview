from dataclasses import replace
from datetime import datetime, timezone
import unittest

from nexus.core.documents import EffectiveStatus, effective_status
from nexus.core.models import RetrievalBudget, RetrievalRequest
from nexus.process.internal_bundle import retrieve_internal_bundle
from nexus.security.transactional import MemoryEvidenceAuthority
from nexus.storage.snapshot import ImmutableSnapshot, SnapshotRecord
from tests.unit.test_internal_procedural_retrieval import record


def date(year):
    return datetime(year, 1, 1, tzinfo=timezone.utc)


def dated(name, text, start, end, scope="public"):
    base = record(name, text, scope)
    return SnapshotRecord(replace(base.revision, effective_from=start, effective_to=end), text)


class TemporalRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = ImmutableSnapshot("t", (
            dated("a", "Acesso requer aprovação.", date(2025), date(2028)),
            dated("b", "Acesso não requer aprovação.", date(2020), date(2025)),
            dated("c", "aprovação requer cadastro.", date(2025), date(2028)),
            dated("d", "aprovação requer segredo.", None, None, "secret"),
        ))
        self.authority = MemoryEvidenceAuthority(self.snapshot)
        self.authority.grant("t", "alice", "public")
        for name, scope in (("a", "public"), ("b", "public"), ("c", "public"), ("d", "secret")):
            self.authority.set_scope("t", name, scope)
        self.session = self.authority.issue_session("t", "alice", "host")

    def retrieve(self, when):
        request = RetrievalRequest("Acesso", RetrievalBudget(0, 100, 3, 20, 10000, 20),
                                   as_of=when, snapshot_id=self.snapshot.snapshot_id)
        return retrieve_internal_bundle(self.authority, self.session, request)

    def test_half_open_bounds_and_unknown(self):
        revision = self.snapshot.records[0].revision
        self.assertEqual(effective_status(revision, date(2025)), EffectiveStatus.EFFECTIVE)
        self.assertEqual(effective_status(revision, date(2028)), EffectiveStatus.OUTSIDE_INTERVAL)
        self.assertEqual(effective_status(replace(revision, effective_to=None), date(2026)), EffectiveStatus.UNKNOWN)
        self.assertEqual(effective_status(replace(revision, effective_to=None), date(2024)), EffectiveStatus.OUTSIDE_INTERVAL)
        with self.assertRaises(ValueError):
            effective_status(revision, datetime(2026, 1, 1))

    def test_expired_conflict_excluded_before_search_and_graph(self):
        bundle = self.retrieve(date(2026))
        self.assertEqual({span.document_revision_id for span in bundle.evidence}, {"a", "c"})
        self.assertEqual(bundle.conflicts, ())
        self.assertFalse(any("unknown validity" in gap.description for gap in bundle.missing_information))
        process, = bundle.process_candidates
        self.assertEqual(len(process.relations), 2)

    def test_unknown_boundary_retained_and_reported(self):
        original = self.snapshot.records[0]
        unknown = SnapshotRecord(replace(original.revision, effective_to=None), original.text)
        snapshot = ImmutableSnapshot("t", (unknown,))
        authority = MemoryEvidenceAuthority(snapshot)
        authority.grant("t", "alice", "public")
        authority.set_scope("t", "a", "public")
        session = authority.issue_session("t", "alice", "host")
        request = RetrievalRequest("Acesso", RetrievalBudget(0, 100, 2, 20, 10000, 20),
                                   as_of=date(2026), snapshot_id=snapshot.snapshot_id)
        bundle = retrieve_internal_bundle(authority, session, request)
        self.assertTrue(bundle.evidence)
        self.assertTrue(any("unknown validity" in gap.description for gap in bundle.missing_information))

    def test_without_date_preserves_candidate_conflict(self):
        bundle = self.retrieve(None)
        self.assertEqual(len(bundle.conflicts), 1)
        self.assertEqual({s.document_revision_id for s in bundle.evidence}, {"a", "b", "c"})


if __name__ == "__main__":
    unittest.main()
