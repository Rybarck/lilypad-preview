import unittest
from concurrent.futures import ThreadPoolExecutor
from nexus.core.budget import BudgetExhausted, CumulativeBudget
from nexus.core.models import RetrievalBudget


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.time = 10.0
        self.budget = CumulativeBudget(RetrievalBudget(10, 3, 2, 1, 100, 2), clock=lambda: self.time)

    def test_cumulative_and_failure_atomic(self):
        self.budget.consume("tokens", 7)
        with self.assertRaises(BudgetExhausted):
            self.budget.consume("tokens", 4)
        self.assertEqual(self.budget.remaining("tokens"), 3)
        self.budget.consume("tokens", 3)
        self.assertEqual(self.budget.remaining("tokens"), 0)

    def test_deadline_shared_across_operations(self):
        self.budget.consume("iterations", 1)
        self.time = 10.1
        with self.assertRaises(BudgetExhausted):
            self.budget.consume("candidates", 1)
        self.assertEqual(self.budget.remaining("candidates"), 3)

    def test_hops_and_fanout_are_per_expansion(self):
        self.budget.check_expansion(depth=2, fanout=2)
        self.budget.check_expansion(depth=2, fanout=2)
        with self.assertRaises(BudgetExhausted):
            self.budget.check_expansion(depth=3, fanout=0)
        with self.assertRaises(BudgetExhausted):
            self.budget.check_expansion(depth=0, fanout=3)

    def test_invalid_resources_and_amounts(self):
        for amount in (-1, True, 1.5):
            with self.assertRaises(ValueError):
                self.budget.consume("tokens", amount)
        with self.assertRaises(ValueError):
            self.budget.consume("unknown", 1)
        with self.assertRaises(ValueError):
            self.budget.check_expansion(depth=True, fanout=0)

    def test_concurrent_reservations_do_not_overspend(self):
        def reserve(_):
            try:
                self.budget.consume("tokens", 1)
                return 1
            except BudgetExhausted:
                return 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(reserve, range(30))), 10)
        self.assertEqual(self.budget.remaining("tokens"), 0)


if __name__ == "__main__":
    unittest.main()
