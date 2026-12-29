import unittest
from unittest.mock import patch

from nexus.core.models import SupportGroup
from nexus.process.support import SupportAvailability, assess_support


class ProcessSupportTests(unittest.TestCase):
    def test_all_items_of_one_alternative_are_needed(self):
        groups = (SupportGroup(("a", "b")), SupportGroup(("c",)))
        result = assess_support(groups, frozenset({"a"}))
        self.assertEqual(result.availability, SupportAvailability.INCOMPLETE)
        self.assertEqual(result.complete_group_indices, ())
        result = assess_support(groups, frozenset({"a", "c"}))
        self.assertEqual(result.availability, SupportAvailability.COMPLETE)
        self.assertEqual(result.complete_group_indices, (1,))
        self.assertEqual(assess_support(groups, frozenset({"a", "b", "c"})).complete_group_indices, (0, 1))

    def test_no_declared_support_is_not_complete(self):
        self.assertEqual(assess_support((), frozenset()).availability, SupportAvailability.NO_SUPPORT)
        self.assertEqual(assess_support((SupportGroup(("a",)),), frozenset()).availability,
                         SupportAvailability.INCOMPLETE)

    def test_invalid_or_excess_inputs_fail_without_partial_assessment(self):
        for groups, ids in (([], frozenset()), (("a",), frozenset()), ((), {"a"}), ((), frozenset({" "}))):
            with self.subTest(groups=groups, ids=ids), self.assertRaises(ValueError):
                assess_support(groups, ids)
        with patch("nexus.process.support.MAX_GROUPS", 0), self.assertRaises(ValueError):
            assess_support((SupportGroup(("a",)),), frozenset())
        with patch("nexus.process.support.MAX_REFERENCES", 1), self.assertRaises(ValueError):
            assess_support((SupportGroup(("a", "b")),), frozenset())
        with patch("nexus.process.support.MAX_AVAILABLE", 0), self.assertRaises(ValueError):
            assess_support((), frozenset({"a"}))


if __name__ == "__main__":
    unittest.main()
