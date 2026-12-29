"""Generate bounded local retrieval predictions without loading evaluation gold.

Inputs must be synthetic or fully pre-authorized non-sensitive text. This is a
small experimental producer, not EnterpriseBench, an ACL boundary or a model
quality evaluation. The caller must isolate gold from this process externally.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from nexus.local_lab import LocalLab

MAX_INPUT_BYTES = 2_000_000
MAX_QUERIES = 100


def _load(path: str) -> object:
    with Path(path).open("rb") as source:
        data = source.read(MAX_INPUT_BYTES + 1)
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError("input exceeds 2 MB")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("invalid JSON constant")))


def predict(corpus: object, queries: object, *, strategy: str, limit: int = 5) -> dict:
    """Return evaluator-compatible IDs of retrieved chunks; no gold is accepted.

    The atlas option selects chunks containing an expanded requirement first,
    then fills remaining slots with BM25 chunks. It uses the existing bounded
    lexical seed search and exact-label expansion. Candidates spanning multiple
    chunks cannot be mapped unambiguously and are omitted. A shared result cap
    does not imply equal computational budgets; the atlas performs extra work.
    """
    if strategy not in ("bm25", "atlas") or type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("invalid strategy or limit")
    if not isinstance(corpus, dict) or set(corpus) != {"documents"} or not isinstance(corpus["documents"], list):
        raise ValueError("invalid corpus")
    if not isinstance(queries, dict) or set(queries) != {"queries"} or not isinstance(queries["queries"], list) or len(queries["queries"]) > MAX_QUERIES:
        raise ValueError("invalid queries")
    lab = LocalLab()
    for item in corpus["documents"]:
        if not isinstance(item, dict) or set(item) != {"name", "text"}:
            raise ValueError("invalid document")
        lab.add(item["name"], item["text"])
    records = []
    seen_queries = set()
    for item in queries["queries"]:
        if not isinstance(item, dict) or set(item) != {"query_id", "query"}:
            raise ValueError("invalid query record")
        query_id, query = item["query_id"], item["query"]
        if not isinstance(query_id, str) or not query_id.strip() or len(query_id) > 512 or query_id in seen_queries:
            raise ValueError("invalid or duplicate query id")
        seen_queries.add(query_id)
        baseline = lab.search(query, limit=limit, strategy="bm25")
        ids = []
        seen_ids = set()
        if strategy == "atlas":
            expanded = lab.search_requirement_neighbors(query, limit=limit, max_hops=2)
            docs = {doc.parsed.revision_id: doc.parsed for doc in lab._documents}
            for candidate in expanded["results"]:
                span = candidate["span"]
                document = docs[span["document_revision_id"]]
                matches = [chunk for chunk in document.chunks
                           if chunk.evidence.start <= span["start"] and chunk.evidence.end >= span["end"]]
                if len(matches) == 1:
                    item_id = matches[0].evidence.evidence_id
                    if item_id not in seen_ids:
                        ids.append(item_id)
                        seen_ids.add(item_id)
        for hit in baseline["results"]:
            item_id = hit["span"]["evidence_id"]
            if len(ids) >= limit:
                break
            if item_id not in seen_ids:
                ids.append(item_id)
                seen_ids.add(item_id)
        records.append({"query_id": query_id, "evidence_ids": ids[:limit]})
    return {"queries": records}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--queries", required=True)
    parser.add_argument("--strategy", choices=("bm25", "atlas"), required=True)
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    print(json.dumps(predict(_load(args.corpus), _load(args.queries), strategy=args.strategy, limit=args.limit),
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
