import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from unittest.mock import patch

from nexus.security.sources import MemorySourceRegistry


class SourceRegistryTests(unittest.TestCase):
    def test_default_deny_reclassification_and_removal(self):
        registry = MemorySourceRegistry()
        with self.assertRaisesRegex(PermissionError, "^access denied$"):
            registry.current("a", "doc")
        registry.set_scope("a", "doc", "public")
        before = registry.current("a", "doc")
        registry.set_scope("a", "doc", "private")
        after = registry.current("a", "doc")
        self.assertEqual(after.scope_id, "private")
        self.assertGreater(after.registry_revision, before.registry_revision)
        registry.remove("a", "doc")
        with self.assertRaisesRegex(PermissionError, "^access denied$"):
            registry.current("a", "doc")
        registry.set_scope("a", "doc", "public")
        restored = registry.current("a", "doc")
        self.assertGreater(restored.registry_revision, after.registry_revision)
        self.assertEqual(restored.scope_id, before.scope_id)
        self.assertNotEqual(restored.registry_revision, before.registry_revision)

    def test_tenants_and_idempotent_changes(self):
        registry = MemorySourceRegistry()
        registry.set_scope("a", "same", "one")
        registry.set_scope("b", "same", "two")
        initial = registry.current("a", "same")
        registry.set_scope("a", "same", "one")
        registry.remove("a", "missing")
        self.assertEqual(registry.current("a", "same"), initial)
        registry.remove("b", "same")
        self.assertEqual(registry.current("a", "same").scope_id, "one")
        self.assertGreater(registry.current("a", "same").registry_revision, initial.registry_revision)
        with self.assertRaises(PermissionError):
            registry.current("b", "same")
        with self.assertRaises(FrozenInstanceError):
            initial.scope_id = "changed"

    def test_validation_and_synchronized_mutations(self):
        registry = MemorySourceRegistry()
        for tenant, doc, scope in (("", "d", "s"), ("a", " ", "s"), ("a", "d", ""), ("a", "d", "x" * 513)):
            with self.assertRaises(ValueError):
                registry.set_scope(tenant, doc, scope)
        with self.assertRaises(PermissionError):
            registry.current(None, "d")
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda i: registry.set_scope("a", str(i), "scope"), range(100)))
        self.assertEqual(registry.current("a", "0").registry_revision, 100)
        self.assertTrue(all(registry.current("a", str(i)).scope_id == "scope" for i in range(100)))

    def test_source_capacity_rejection_is_atomic_and_capacity_recovers(self):
        with patch("nexus.security.sources.MAX_SOURCES", 1):
            registry = MemorySourceRegistry()
            registry.set_scope("a", "one", "public")
            before = registry.current("a", "one")
            registry.set_scope("a", "one", "public")
            with self.assertRaisesRegex(ValueError, "source limit"):
                registry.set_scope("a", "two", "public")
            self.assertEqual(registry.current("a", "one"), before)
            with self.assertRaises(PermissionError):
                registry.current("a", "two")
            registry.set_scope("a", "one", "private")
            self.assertEqual(registry.current("a", "one").scope_id, "private")
            registry.remove("a", "one")
            registry.set_scope("a", "two", "public")
            self.assertEqual(registry.current("a", "two").scope_id, "public")


if __name__ == "__main__":
    unittest.main()
