import concurrent.futures
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexus.conversation.versions import WorkspaceVersions


class WorkspaceVersionsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "versions.sqlite"
        self.versions = WorkspaceVersions(self.path)

    def tearDown(self):
        self.versions.close()
        self.temp.cleanup()

    def test_stamp_survives_reopen_and_aba_changes_never_restore_it(self):
        before = self.versions.register("alice", "workspace")
        self.assertEqual(before, self.versions.register("alice", "workspace"))
        self.assertTrue(self.versions.is_current("alice", "workspace", before))
        after_first_mutation = self.versions.advance("alice", "workspace")
        after_reversion = self.versions.advance("alice", "workspace")
        self.assertFalse(self.versions.is_current("alice", "workspace", before))
        self.assertFalse(self.versions.is_current("alice", "workspace", after_first_mutation))
        self.versions.close()
        self.versions = WorkspaceVersions(self.path)
        self.assertTrue(self.versions.is_current("alice", "workspace", after_reversion))
        self.assertEqual(after_reversion["generation"], before["generation"] + 2)

    def test_cross_owner_workspace_and_malformed_metadata_fail_closed(self):
        stamp = self.versions.register("alice", "workspace")
        self.versions.register("alice", "other")
        self.versions.register("bob", "workspace")
        self.assertFalse(self.versions.is_current("alice", "other", stamp))
        self.assertFalse(self.versions.is_current("bob", "workspace", stamp))
        self.assertFalse(self.versions.is_current("alice", "absent", stamp))
        for malformed in (None, {}, {"namespace": stamp["namespace"], "generation": True},
                          {"namespace": stamp["namespace"], "generation": -1},
                          {"namespace": stamp["namespace"], "generation": 0, "extra": 1},
                          {"namespace": "x" * 129, "generation": 0}):
            self.assertFalse(self.versions.is_current("alice", "workspace", malformed))
        with self.assertRaisesRegex(PermissionError, "^workspace unavailable$"):
            self.versions.current("alice", "absent")
        with self.assertRaisesRegex(PermissionError, "^workspace unavailable$"):
            self.versions.advance("alice", "absent")

    def test_fresh_registry_namespace_does_not_accept_old_stamp(self):
        old = self.versions.register("alice", "workspace")
        fresh = WorkspaceVersions(Path(self.temp.name) / "fresh.sqlite")
        try:
            new = fresh.register("alice", "workspace")
            self.assertEqual(old["generation"], new["generation"])
            self.assertNotEqual(old["namespace"], new["namespace"])
            self.assertFalse(fresh.is_current("alice", "workspace", old))
        finally:
            fresh.close()

    def test_concurrent_advances_across_connections_are_monotonic(self):
        before = self.versions.register("alice", "workspace")
        second = WorkspaceVersions(self.path)
        try:
            def advance(index):
                target = self.versions if index % 2 else second
                return target.advance("alice", "workspace")["generation"]
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                generations = list(pool.map(advance, range(30)))
            self.assertEqual(set(generations), set(range(1, 31)))
            self.assertFalse(self.versions.is_current("alice", "workspace", before))
            self.assertEqual(self.versions.current("alice", "workspace")["generation"], 30)
        finally:
            second.close()

    def test_capacity_and_generation_exhaustion_fail_without_change(self):
        stamp = self.versions.register("alice", "workspace")
        with patch("nexus.conversation.versions.MAX_WORKSPACES", 1):
            with self.assertRaisesRegex(ValueError, "workspace limit"):
                self.versions.register("bob", "other")
        with patch("nexus.conversation.versions.MAX_GENERATION", 0):
            with self.assertRaisesRegex(ValueError, "generation limit"):
                self.versions.advance("alice", "workspace")
        self.assertEqual(self.versions.current("alice", "workspace"), stamp)
        for invalid in ("", " ", "x" * 257, "\ud800"):
            with self.assertRaises(ValueError):
                self.versions.register(invalid, "workspace")


if __name__ == "__main__":
    unittest.main()
