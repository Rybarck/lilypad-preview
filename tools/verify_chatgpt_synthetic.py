"""Opt-in real ChatGPT test with an entirely synthetic in-memory corpus.

This consumes plan usage and makes real network requests. No workspace sources,
conversation history, account identifiers, or credentials are printed or sent
as corpus. Use --consent to run; model selection is temporary for this process.
"""
from __future__ import annotations

import argparse
import json
from time import perf_counter

from nexus.ai.chatgpt import ChatGPTProvider
from nexus.ai.chatgpt_oauth import ChatGPTAuthManager
from nexus.ai.chatgpt_storage import ChatGPTCredentialStore
from nexus.ai.retrieval import LexicalIndex
from nexus.conversation.agent import run_turn
from nexus.conversation.tools import find_candidate_requirements
from nexus.ingestion.text import verify_span
from nexus.local_lab import LocalLab


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--consent", action="store_true", help="permit real ChatGPT usage")
    parser.add_argument("--model", default="gpt-6.2-sol")
    args = parser.parse_args()
    if not args.consent:
        parser.error("--consent is required for real model usage")
    manager = ChatGPTAuthManager(ChatGPTCredentialStore(".nexus-data/chatgpt-credentials.sqlite3"), timeout=30)
    try:
        profile = manager.active_profile()
        if not profile or not manager._plan_allowed(profile):
            raise RuntimeError("NEXUS ChatGPT session or plan authorization unavailable")
        if args.model not in {item["id"] for item in manager.list_models()}:
            raise RuntimeError("model not present in account catalog")
        class TemporaryModel:
            def active_profile(self):
                current = manager.active_profile()
                return {**current, "selected_model": args.model} if current else None
            def access_token(self, profile_id):
                return manager.access_token(profile_id)
        provider = ChatGPTProvider(TemporaryModel(), timeout=60)
        lab = LocalLab()
        lab.add("afirmativa.txt", "Acesso requer aprovação.")
        lab.add("negativa.txt", "Acesso não requer aprovação.")
        lab.add("condicao.txt", "Se aprovado, Acesso requer registro.")
        lab.add("distrator.txt", "Transporte requer seguro.")
        lexical = LexicalIndex.build([doc.parsed for doc in lab._documents])
        class Index:
            strategy = "lexical"
            def search(self, query, model, *, strategy="lexical", limit=5):
                return lexical.search(query, model, strategy=strategy, limit=limit)
            def candidate_requirements(self, query, *, limit=5, seed_spans=()):
                return find_candidate_requirements(lab, query, limit=limit, seed_spans=seed_spans)
        started = perf_counter()
        result = run_turn(provider, Index(), "Quais são os requisitos e divergências para Acesso?", [])
        by_revision = {doc.parsed.revision_id: doc.parsed for doc in lab._documents}
        references_valid = all(verify_span(by_revision[span.document_revision_id], span)
                               for claim in result.claims for span in claim.evidence)
        print(json.dumps({"synthetic": True, "model": args.model, "status": result.status,
                          "elapsed_seconds": round(perf_counter() - started, 3),
                          "activities": [{"tool": a.tool, "results": a.results} for a in result.activities],
                          "claims": [claim.text for claim in result.claims], "gaps": list(result.gaps),
                          "references_integrity_verified": references_valid,
                          "last_call_usage_only": provider.last_usage}, ensure_ascii=False, indent=2))
    finally:
        manager.close()


if __name__ == "__main__":
    main()
