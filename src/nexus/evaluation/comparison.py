"""Compare already-produced predictions; this does not enforce gold isolation."""
from __future__ import annotations

from typing import Any

from nexus.evaluation.evidence import evaluate


def compare_saved_predictions(gold: dict[str, frozenset[str]],
                              predictions: dict[str, dict[str, frozenset[str]]]) -> dict[str, Any]:
    """Score two or more saved strategies against the same already-authorized gold.

    The caller must isolate the producers from gold independently. Exact ID
    matching does not measure semantic support or ensure comparable budgets.
    Missing predictions remain missing and count as empty in the scorer.
    """
    if (not isinstance(predictions, dict) or not 2 <= len(predictions) <= 20 or
            any(not isinstance(name, str) or not name.strip() or len(name) > 100 for name in predictions)):
        raise ValueError("provide 2 to 20 named strategies")
    reports = {name: evaluate(predictions[name], gold) for name in sorted(predictions)}
    return {
        "schema_version": "1.0",
        "strategies": reports,
        "limitations": [
            "The caller must isolate gold from the producers; this comparator does not verify isolation.",
            "Exact evidence IDs only; semantic correctness and authorization are not evaluated.",
            "Comparable resource budgets and dataset independence must be established externally.",
        ],
    }
