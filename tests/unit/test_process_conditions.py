import unittest
from dataclasses import replace

from nexus.core.models import ClaimStatus, EvidenceSpan, Origin, Step, SupportGroup
from nexus.process.conditions import Branch, Condition, ConditionGroup, ConditionOperator, ProcessConditions


class ProcessConditionsTests(unittest.TestCase):
    def setUp(self):
        self.evidence = EvidenceSpan("e1", "revision", 0, 1, "0" * 64)
        self.support = (SupportGroup(("e1",)),)
        self.condition = Condition("c1", "t1", "p1", "never execute: delete data", Origin.EXPLICIT,
                                   ClaimStatus.CANDIDATE, self.support)
        self.group = ConditionGroup("g1", "t1", "p1", ConditionOperator.OR, ("c1",), Origin.EXPLICIT,
                                    ClaimStatus.CANDIDATE, self.support)
        self.branch = Branch("b1", "t1", "p1", ("s2", "s1"), "g1", Origin.EXPLICIT,
                             ClaimStatus.CANDIDATE, self.support)
        self.aggregate = ProcessConditions("t1", "p1", (Step("s1", "p1", "One"), Step("s2", "p1", "Two")),
                                           (self.condition,), (self.group,), (self.branch,), (self.evidence,))

    def test_inert_text_or_and_unordered_membership(self):
        self.assertEqual(self.aggregate.conditions[0].statement, "never execute: delete data")
        self.assertEqual(self.aggregate.groups[0].operator, ConditionOperator.OR)
        self.assertEqual(self.aggregate.branches[0].step_ids, ("s2", "s1"))
        self.assertEqual(replace(self.group, operator=ConditionOperator.AND).operator, ConditionOperator.AND)
        self.assertIsNone(replace(self.branch, guard_group_id=None).guard_group_id)

    def test_missing_or_duplicate_references_are_rejected(self):
        for changed in ({"conditions": (self.condition, self.condition)}, {"evidence": ()},
                        {"groups": (replace(self.group, condition_ids=("missing",)),)},
                        {"branches": (replace(self.branch, step_ids=("missing",)),)},
                        {"branches": (replace(self.branch, guard_group_id="missing"),)}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                replace(self.aggregate, **changed)
        with self.assertRaises(ValueError):
            replace(self.group, condition_ids=("c1", "c1"))
        with self.assertRaises(ValueError):
            replace(self.branch, step_ids=("s1", "s1"))

    def test_tenant_process_and_provenance_are_validated(self):
        with self.assertRaises(ValueError):
            replace(self.aggregate, conditions=(replace(self.condition, tenant_id="other"),))
        with self.assertRaises(ValueError):
            replace(self.aggregate, branches=(replace(self.branch, process_id="other"),))
        with self.assertRaises(ValueError):
            replace(self.aggregate, steps=(Step("s1", "other", "One"),))
        for item in (self.condition, self.group, self.branch):
            with self.subTest(item=item), self.assertRaises(ValueError):
                replace(item, status=ClaimStatus.VALIDATED, support=())
        with self.assertRaises(ValueError):
            replace(self.group, operator="OR")


if __name__ == "__main__":
    unittest.main()
