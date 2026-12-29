import unittest

from nexus.evaluation.comparison import compare_saved_predictions


class ComparisonTests(unittest.TestCase):
    def test_uses_same_gold_and_keeps_missing_queries(self):
        gold = {"q1": frozenset(("a", "b")), "q2": frozenset(("c",))}
        predictions = {"baseline": {"q1": frozenset(("a",))},
                       "candidate": {"q1": frozenset(("a", "b")), "q2": frozenset(("x",))}}
        result = compare_saved_predictions(gold, predictions)["strategies"]
        self.assertEqual(result["baseline"]["summary"]["micro"]["fn"], 2)
        self.assertEqual(result["baseline"]["summary"]["missing_predictions"], 1)
        self.assertEqual(result["candidate"]["summary"]["micro"]["tp"], 2)
        self.assertEqual(result["candidate"]["summary"]["micro"]["fp"], 1)

    def test_invalid_strategies_and_unexpected_query_fail(self):
        with self.assertRaises(ValueError):
            compare_saved_predictions({}, {"only": {}})
        with self.assertRaises(ValueError):
            compare_saved_predictions({"q": frozenset()}, {"one": {}, "two": {"unknown": frozenset()}})


if __name__ == "__main__":
    unittest.main()
