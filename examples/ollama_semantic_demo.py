"""Opt-in experiment: synthetic corpus -> extraction -> embeddings -> cited answer.

Requires an already running Ollama server and models explicitly supplied by the
operator. It never downloads models or transmits private workspace documents.
"""
import argparse
from dataclasses import asdict
import json

from nexus.ai.extraction import extract_candidates
from nexus.ai.ollama import OllamaProvider
from nexus.ai.pipeline import answer_question
from nexus.ai.retrieval import SemanticIndex
from nexus.ingestion.text import parse_utf8
from nexus.local_lab import DEMO


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chat-model", required=True)
    parser.add_argument("--embedding-model", required=True)
    parser.add_argument("--extraction-model", help="Optional separate extraction model; defaults to chat model")
    parser.add_argument("--question", default="Quais requisitos para criar uma conta corporativa?")
    args = parser.parse_args()
    provider = OllamaProvider(chat_model=args.chat_model, embedding_model=args.embedding_model)
    extractor = OllamaProvider(chat_model=args.extraction_model or args.chat_model, embedding_model=args.embedding_model)
    documents = [parse_utf8(text.encode("utf-8"), revision_id=f"synthetic:{name}", max_chunk_chars=500)
                 for name, text in DEMO]
    candidates = [extract_candidates(doc, extractor) for doc in documents]
    index = SemanticIndex.build(documents, provider)
    answer = answer_question(args.question, index, provider, provider)
    print(json.dumps({"candidates": [asdict(item) for item in candidates], "answer": asdict(answer)},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
