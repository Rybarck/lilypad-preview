"""Score saved evidence identifiers against separately supplied gold labels.

This module never calls retrieval. It cannot prove that another process did not
read the gold: experiment runners must isolate the retrieval process themselves.
"""
from __future__ import annotations

import csv
import json
import os
from tempfile import TemporaryDirectory
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 10_000_000
MAX_QUERIES = 10_000
MAX_TOTAL_IDS = 500_000
MAX_ID_CHARS = 512


def _valid_id(value: object) -> bool:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_ID_CHARS:
        return False
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        return False
    return True


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON property: {key}")
        result[key] = value
    return result


def _validate(data: object) -> dict[str, frozenset[str]]:
    if not isinstance(data, dict) or set(data) != {"queries"} or not isinstance(data["queries"], list):
        raise ValueError('Expected an object containing only a "queries" array')
    if len(data["queries"]) > MAX_QUERIES:
        raise ValueError("Too many queries")
    queries: dict[str, frozenset[str]] = {}
    total = 0
    for record in data["queries"]:
        if not isinstance(record, dict) or set(record) != {"query_id", "evidence_ids"}:
            raise ValueError('Each query must contain only "query_id" and "evidence_ids"')
        query_id, evidence = record["query_id"], record["evidence_ids"]
        if not _valid_id(query_id):
            raise ValueError("query_id must be a nonempty string of at most 512 characters")
        if query_id in queries:
            raise ValueError(f"Duplicate query_id: {query_id}")
        if not isinstance(evidence, list):
            raise ValueError("evidence_ids must be an array")
        total += len(evidence)
        if total > MAX_TOTAL_IDS:
            raise ValueError("Too many evidence IDs")
        if any(not _valid_id(item) for item in evidence):
            raise ValueError("Evidence IDs must be nonempty strings of at most 512 characters")
        if len(set(evidence)) != len(evidence):
            raise ValueError(f"Duplicate evidence ID in query: {query_id}")
        queries[query_id] = frozenset(evidence)
    return queries


def load_queries(path: str | Path) -> dict[str, frozenset[str]]:
    """Read bounded UTF-8 JSON, rejecting duplicate fields and invalid schema."""
    with Path(path).open("rb") as source:
        raw = source.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("Input file exceeds 10 MB")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Invalid JSON constant")))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f"Invalid UTF-8 JSON: {exc}") from exc
    return _validate(data)


def _scores(tp: int, fp: int, fn: int) -> dict[str, float | None]:
    # F1 is computed directly from counts; both sets empty makes it undefined.
    return {"precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None}


def evaluate(predictions: dict[str, frozenset[str]], gold: dict[str, frozenset[str]]) -> dict[str, Any]:
    """Score exact ID matches. Missing predictions count as empty and are marked.

    Pass mappings produced by load_queries. Gold must already be restricted to
    the principal and policy under evaluation; this function does not enforce ACL.
    """
    def to_payload(value: object) -> dict[str, Any]:
        if not isinstance(value, dict) or any(not isinstance(ids, frozenset) for ids in value.values()):
            raise ValueError("Expected mappings returned by load_queries")
        return {"queries": [{"query_id": q, "evidence_ids": list(ids)} for q, ids in value.items()]}

    predictions = _validate(to_payload(predictions))
    gold = _validate(to_payload(gold))
    unknown = predictions.keys() - gold.keys()
    if unknown:
        raise ValueError(f"Predictions contain query IDs absent from gold: {', '.join(sorted(unknown))}")
    rows: list[dict[str, Any]] = []
    for query_id in sorted(gold):
        expected = gold[query_id]
        actual = predictions.get(query_id, frozenset())
        tp, fp, fn = len(actual & expected), len(actual - expected), len(expected - actual)
        rows.append({"query_id": query_id,
                     "prediction_status": "present" if query_id in predictions else "missing",
                     "tp": tp, "fp": fp, "fn": fn, **_scores(tp, fp, fn)})
    tp, fp, fn = (sum(row[name] for row in rows) for name in ("tp", "fp", "fn"))
    macro: dict[str, dict[str, Any]] = {}
    for metric in ("precision", "recall", "f1"):
        values = [row[metric] for row in rows if row[metric] is not None]
        macro[metric] = {"value": sum(values) / len(values) if values else None,
                         "eligible_queries": len(values)}
    return {"schema_version": "1.0", "matching": "exact_evidence_id",
            "queries": rows,
            "summary": {"total_queries": len(rows),
                        "missing_predictions": sum(row["prediction_status"] == "missing" for row in rows),
                        "micro": {"tp": tp, "fp": fp, "fn": fn, **_scores(tp, fp, fn)},
                        "macro": macro},
            "limitations": ["Exact IDs only; no span overlap, alternate evidence groups or semantic support.",
                            "Gold must already reflect the evaluated principal and current policy; ACL is not evaluated.",
                            "This scorer does not isolate or audit the process that produced predictions."]}


def write_reports(report: dict[str, Any], json_path: str | Path, csv_path: str | Path) -> None:
    """Publish complete reports without replacing existing output files.

    Each output is staged beside its destination and published through an
    exclusive hard link. Both filesystems must support hard links. A failure
    between the two links can leave the first complete output in place; it is
    never removed because another process may have replaced that path.
    """
    json_path, csv_path = Path(json_path), Path(csv_path)
    if json_path.resolve() == csv_path.resolve():
        raise ValueError("JSON and CSV output paths must differ")
    # Check early for a useful failure before serializing. The hard links below
    # remain the atomic, exclusive checks in case another process races us.
    for path in (json_path, csv_path):
        if os.path.lexists(path):
            raise FileExistsError(f"Output already exists: {path}")
    with TemporaryDirectory(dir=json_path.parent, prefix=".nexus-report-") as json_dir, \
         TemporaryDirectory(dir=csv_path.parent, prefix=".nexus-report-") as csv_dir:
        staged_json, staged_csv = Path(json_dir) / "report.json", Path(csv_dir) / "report.csv"
        with staged_json.open("x", encoding="utf-8", newline="\n") as json_file, \
             staged_csv.open("x", encoding="utf-8", newline="") as csv_file:
            json.dump(report, json_file, ensure_ascii=False, indent=2, allow_nan=False)
            json_file.write("\n")
            fields = ["row_type", "query_id", "prediction_status", "tp", "fp", "fn", "precision", "recall", "f1",
                      "precision_eligible_queries", "recall_eligible_queries", "f1_eligible_queries"]
            writer = csv.DictWriter(csv_file, fieldnames=fields)
            writer.writeheader()
            for row in report["queries"]:
                # Spreadsheet apps may execute formulas in untrusted IDs.
                query_id = row["query_id"]
                if query_id.lstrip().startswith(("=", "+", "-", "@")):
                    query_id = "'" + query_id
                writer.writerow({"row_type": "query", **row, "query_id": query_id})
            summary = report["summary"]
            writer.writerow({"row_type": "micro", **summary["micro"]})
            macro = summary["macro"]
            writer.writerow({"row_type": "macro", **{key: value["value"] for key, value in macro.items()},
                             **{key + "_eligible_queries": value["eligible_queries"] for key, value in macro.items()}})
        # Publish CSV first so a pre-existing CSV never creates a JSON output.
        # Do not unlink a published path on failure: it could have been replaced.
        os.link(staged_csv, csv_path)
        os.link(staged_json, json_path)
