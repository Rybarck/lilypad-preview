"""Recompute a saved Studio turn's lexical ranking on the current local corpus.

Run with PYTHONPATH=src. The database is opened read-only; output can reveal
source identifiers and should be handled as corpus data. This is not an ACL.
"""
import argparse
import json
from pathlib import Path
import sqlite3

from nexus.ai.diagnostics import audit_lexical
from nexus.ai.retrieval import LexicalIndex
from nexus.local_lab import LocalLab


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("message_id", type=int, help="ID of the saved assistant message")
    parser.add_argument("--output", type=Path, help="Optional UTF-8 JSON output path")
    args = parser.parse_args()
    with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        corpus = db.execute("SELECT payload FROM nexus_local_corpus WHERE id=1").fetchone()
        message = db.execute("SELECT metadata FROM nexus_messages WHERE id=? AND role='assistant'",
                             (args.message_id,)).fetchone()
    if corpus is None or message is None:
        raise ValueError("corpus or assistant message not found")
    lab = LocalLab()
    for name, content in json.loads(corpus[0]):
        lab.add(name, content)
    meta = json.loads(message[0])
    activities = [a for a in meta["activities"] if a["tool"] == "lexical_search"]
    if len(activities) != 1:
        raise ValueError("expected one recorded lexical search")
    sources = [source["evidence"]["evidence_id"] for source in meta["sources"]]
    cited = {span["evidence_id"] for claim in meta["claims"] for span in claim["evidence"]}
    index = LexicalIndex.build([doc.parsed for doc in lab._documents])
    trace = audit_lexical(index, activities[0]["query"], limit=5, supplied_ids=sources, cited_ids=cited)
    names = {doc.parsed.revision_id: doc.name for doc in lab._documents}
    for row in trace["chunks"]:
        row["document"] = names[row["evidence"]["document_revision_id"]]
    trace["indexed_documents"] = len(lab._documents)
    trace["recorded_message_id"] = args.message_id
    result = json.dumps(trace, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(result, encoding="utf-8")
    else:
        print(result, end="")


if __name__ == "__main__":
    main()
