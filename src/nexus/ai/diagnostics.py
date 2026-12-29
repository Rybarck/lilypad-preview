"""Offline lexical retrieval audit for a fully pre-authorized local corpus.

This is not an authorization boundary and must not be exposed to untrusted
users. Traces may reveal every indexed evidence ID. Citations show selection,
not semantic support; a missing citation does not prove a model ignored a span.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Iterable

from nexus.ai.retrieval import LexicalIndex


def audit_lexical(index: LexicalIndex, query: str, *, limit: int = 5,
                  supplied_ids: Iterable[str] = (), cited_ids: Iterable[str] = ()) -> dict:
    """Recompute BM25 ranking and correlate it with recorded generation inputs.

    ``supplied_ids`` and ``cited_ids`` must come from the recorded turn, not
    be guessed from the recomputed ranking. They can be empty when unavailable.
    Rank applies only to positive-score matches; zero-score chunks were in the
    index but ineligible for lexical retrieval. This function is bounded by the
    existing in-memory index limits and does not call a model.
    """
    if not isinstance(index, LexicalIndex):
        raise ValueError("expected lexical index")
    if not isinstance(query, str) or not query.strip() or len(query) > 1000:
        raise ValueError("invalid query")
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("invalid limit")
    supplied, cited = set(supplied_ids), set(cited_ids)
    ranked = index._rank(query)
    ids = {hit.evidence.evidence_id for hit in ranked}
    if not cited <= supplied or not supplied <= ids:
        raise ValueError("recorded sources must belong to the index and citations to the context")
    rows = []
    for position, hit in enumerate(ranked, 1):
        evidence_id = hit.evidence.evidence_id
        matching = hit.score > 0
        rows.append({"evidence": asdict(hit.evidence), "score": hit.score,
                     "rank": position if matching else None,
                     "selection": ("no_term_match" if not matching else
                                   "within_limit" if position <= limit else "below_limit"),
                     "supplied_to_generation": evidence_id in supplied,
                     "cited_in_valid_claim": evidence_id in cited})
    return {"strategy": "lexical_bm25", "query": query, "limit": limit,
            "indexed_chunks": len(rows), "chunks": rows,
            "limitations": ["Recomputed against the supplied index; this does not prove historical index identity.",
                            "Citations identify references, not semantic entailment or model attention.",
                            "No ACL or publication boundary; use only a fully pre-authorized corpus."]}
