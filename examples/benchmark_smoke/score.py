"""Score saved smoke predictions against manually declared source chunks.

Predictions must be produced first. This small fixture is not an isolated or
statistically meaningful benchmark; see README.md in this directory.
"""
import json
import sys
from pathlib import Path

from nexus.evaluation.evidence import evaluate, load_queries
from nexus.local_lab import LocalLab

if len(sys.argv) != 3:
    raise SystemExit("usage: python score.py bm25.json atlas.json")
corpus = json.loads((Path(__file__).parent / "corpus.json").read_text(encoding="utf-8"))
lab = LocalLab()
for document in corpus["documents"]:
    lab.add(document["name"], document["text"])
ids = {doc.name: doc.parsed.chunks[0].evidence.evidence_id for doc in lab._documents}
gold = {"q1": frozenset((ids["a.txt"], ids["b.txt"])),
        "q2": frozenset((ids["c.txt"],)), "q3": frozenset()}
for name, path in zip(("bm25", "atlas"), sys.argv[1:]):
    report = evaluate(load_queries(path), gold)
    print(name, json.dumps(report["summary"]["micro"], ensure_ascii=False))
