import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from nexus.evaluation import evaluate, load_queries, write_reports


class EvaluationTests(unittest.TestCase):
    def test_counts_missing_predictions_and_zero_denominators(self):
        gold = {"q1": frozenset({"a", "b"}), "q2": frozenset({"c"}),
                "q3": frozenset(), "q4": frozenset()}
        predictions = {"q1": frozenset({"a", "x"}), "q3": frozenset(), "q4": frozenset({"x"})}
        report = evaluate(predictions, gold)
        q1, q2, q3, q4 = report["queries"]
        self.assertEqual((q1["tp"], q1["fp"], q1["fn"]), (1, 1, 1))
        self.assertEqual((q1["precision"], q1["recall"], q1["f1"]), (0.5, 0.5, 0.5))
        self.assertEqual(q2["prediction_status"], "missing")
        self.assertIsNone(q2["precision"])
        self.assertEqual((q2["recall"], q2["f1"]), (0, 0))
        self.assertTrue(all(q3[key] is None for key in ("precision", "recall", "f1")))
        self.assertEqual(q4["precision"], 0)
        self.assertIsNone(q4["recall"])
        self.assertEqual(q4["f1"], 0)
        micro = report["summary"]["micro"]
        self.assertEqual((micro["tp"], micro["fp"], micro["fn"]), (1, 2, 2))
        self.assertEqual(micro["precision"], 1 / 3)
        self.assertEqual(report["summary"]["missing_predictions"], 1)
        self.assertEqual(report["summary"]["macro"]["precision"], {"value": 0.25, "eligible_queries": 2})
        self.assertEqual(report["summary"]["macro"]["recall"], {"value": 0.25, "eligible_queries": 2})

    def test_rejects_unknown_queries_and_invalid_schema(self):
        with self.assertRaises(ValueError):
            evaluate({"unknown": frozenset()}, {})
        with self.assertRaises(ValueError):
            evaluate({"q": frozenset({1, "a"})}, {})
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.json"
            for text in ('{"queries":[],"queries":[]}',
                         '{"queries":[{"query_id":"q","evidence_ids":["x","x"]}]}',
                         '{"queries":[{"query_id":"q","evidence_ids":[]},{"query_id":"q","evidence_ids":[]}]}',
                         '{"queries":[{"query_id":1,"evidence_ids":[]}]}',
                         '{"queries":[{"query_id":"q","evidence_ids":[null]}]}',
                         '{"queries":[],"extra":true}'):
                path.write_text(text, encoding="utf-8")
                with self.subTest(text=text), self.assertRaises(ValueError):
                    load_queries(path)

    def test_write_failure_never_publishes_partial_reports(self):
        report = evaluate({"q": frozenset({"a"})}, {"q": frozenset({"a"})})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output, table = root / "result.json", root / "result.csv"
            for target in ("nexus.evaluation.evidence.json.dump", "nexus.evaluation.evidence.csv.DictWriter.writerow"):
                with self.subTest(target=target), patch(target, side_effect=OSError("disk failure")):
                    with self.assertRaises(OSError):
                        write_reports(report, output, table)
                    self.assertFalse(output.exists())
                    self.assertFalse(table.exists())
                    self.assertEqual(list(root.iterdir()), [])

    def test_publication_race_preserves_other_process_file(self):
        report = evaluate({"q": frozenset({"a"})}, {"q": frozenset({"a"})})
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output, table = root / "result.json", root / "result.csv"
            real_link = os.link

            def race(source, target):
                if Path(target) == output:
                    output.write_text("created by another process", encoding="utf-8")
                return real_link(source, target)

            with patch("nexus.evaluation.evidence.os.link", side_effect=race):
                with self.assertRaises(FileExistsError):
                    write_reports(report, output, table)
            self.assertEqual(output.read_text(encoding="utf-8"), "created by another process")
            with table.open(encoding="utf-8", newline="") as source:
                self.assertEqual([row["row_type"] for row in csv.DictReader(source)], ["query", "micro", "macro"])

    def test_json_csv_cli_separate_outputs_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            predictions, gold = root / "pred.json", root / "gold.json"
            predictions.write_text(json.dumps({"queries": [{"query_id": "=SUM(1,1)", "evidence_ids": ["a"]}]}), encoding="utf-8")
            gold.write_text(json.dumps({"queries": [{"query_id": "=SUM(1,1)", "evidence_ids": ["a", "b"]}]}), encoding="utf-8")
            output, table = root / "result.json", root / "result.csv"
            command = [sys.executable, "-m", "nexus.evaluation", "--predictions", str(predictions), "--gold", str(gold), "--json", str(output), "--csv", str(table)]
            completed = subprocess.run(command, capture_output=True, text=True, check=False)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["queries"][0]["recall"], 0.5)
            with table.open(encoding="utf-8", newline="") as source:
                rows = list(csv.DictReader(source))
            self.assertEqual([r["row_type"] for r in rows], ["query", "micro", "macro"])
            self.assertEqual(rows[0]["query_id"], "'=SUM(1,1)")
            self.assertEqual(subprocess.run(command, capture_output=True, text=True).returncode, 2)
            with self.assertRaises(FileExistsError):
                write_reports({}, root / "new.json", table)
            self.assertFalse((root / "new.json").exists())


if __name__ == "__main__":
    unittest.main()
