"""Offline evidence scoring: python -m nexus.evaluation --help."""
import argparse
from pathlib import Path
import sys

from .evidence import evaluate, load_queries, write_reports


def main() -> None:
    parser = argparse.ArgumentParser(description="Score saved predictions against separate gold; retrieval is not invoked.")
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True, dest="json_path")
    parser.add_argument("--csv", type=Path, required=True, dest="csv_path")
    args = parser.parse_args()
    try:
        if args.predictions.resolve() == args.gold.resolve():
            raise ValueError("Predictions and gold must be separate files")
        result = evaluate(load_queries(args.predictions), load_queries(args.gold))
        write_reports(result, args.json_path, args.csv_path)
    except (OSError, ValueError) as exc:
        print(f"Evaluation failed: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc
    print(f"Scored {result['summary']['total_queries']} queries; missing predictions: {result['summary']['missing_predictions']}.")


if __name__ == "__main__":
    main()
