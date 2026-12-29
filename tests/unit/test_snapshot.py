import hashlib
import unittest
from dataclasses import FrozenInstanceError, replace

from nexus.core.documents import DocumentRevision
from nexus.storage import ImmutableSnapshot, SnapshotRecord


def record(name, text, tenant="tenant-a", scope="scope"):
    revision = DocumentRevision(tenant, name, name + "-v1", "memory:" + name,
                                hashlib.sha256(text.encode()).hexdigest(), scope)
    return SnapshotRecord(revision, text)


class SnapshotTests(unittest.TestCase):
    def test_determinism_immutability_and_metadata_binding(self):
        first, second = record("one", "Olá"), record("two", "world")
        snapshot = ImmutableSnapshot("tenant-a", (first, second))
        self.assertEqual(snapshot.snapshot_id, ImmutableSnapshot("tenant-a", (second, first)).snapshot_id)
        changed = SnapshotRecord(replace(first.revision, access_scope_id="other"), first.text)
        self.assertNotEqual(snapshot.snapshot_id, ImmutableSnapshot("tenant-a", (changed, second)).snapshot_id)
        with self.assertRaises(FrozenInstanceError):
            snapshot.tenant_id = "other"
        with self.assertRaises(FrozenInstanceError):
            first.text = "other"

    def test_rejects_bad_digest_cross_tenant_and_duplicates(self):
        first = record("one", "text")
        with self.assertRaises(ValueError):
            SnapshotRecord(first.revision, "altered")
        with self.assertRaises(ValueError):
            ImmutableSnapshot("tenant-b", (first,))
        with self.assertRaises(ValueError):
            ImmutableSnapshot("tenant-a", (first, first))
        other = SnapshotRecord(replace(first.revision, revision_id="another"), first.text)
        with self.assertRaises(ValueError):
            ImmutableSnapshot("tenant-a", (first, other))
        with self.assertRaises(ValueError):
            ImmutableSnapshot("tenant-a", [first])

    def test_empty_and_bounds(self):
        self.assertEqual(len(ImmutableSnapshot("tenant-a", ()).snapshot_id), 64)
        with self.assertRaises(ValueError):
            ImmutableSnapshot("", ())
        oversized = SnapshotRecord(replace(record("a", "ok").revision, source_uri="x" * 4097), "ok")
        with self.assertRaises(ValueError):
            ImmutableSnapshot("tenant-a", (oversized,))
        with self.assertRaises(ValueError):
            SnapshotRecord(record("a", "ok").revision, "x" * 5_000_001)
        with self.assertRaises(ValueError):
            ImmutableSnapshot("tenant-a", (record("a", "ok"),) * 1001)


if __name__ == "__main__":
    unittest.main()
