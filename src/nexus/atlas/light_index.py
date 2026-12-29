"""LightRAG indexing and evidence-backed graph projection for a local corpus.

The caller owns the working directory and publication transaction. Never use
this module as a tenant or authorization boundary.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict
import logging
from pathlib import Path
from threading import Event
from typing import Callable, Sequence

from nexus.ai.lightrag_provider import LightRAGProviders
from nexus.atlas.light_evidence import resolve_chunk_sources, resolve_graph_sources
from nexus.local_lab import Document


async def update_graph(directory: Path, documents: Sequence[Document], previous: dict[str, str],
                       chat_provider: object, embedding_provider: object, *,
                       progress: Callable[[str, str | None, int, int], None] | None = None,
                       cancel: Event | None = None,
                       checkpoint: Callable[[], None] | None = None) -> dict:
    """Update a caller-isolated LightRAG directory and return a bounded projection.

    ``previous`` maps logical document IDs to content hashes of the copied
    index. The caller must discard the whole working directory on failure.
    """
    try:
        from lightrag import LightRAG
    except ImportError as exc:
        raise ValueError("Instale a dependência opcional knowledge-linking para indexar fontes.") from exc
    logging.getLogger("lightrag").setLevel(logging.WARNING)
    logging.getLogger("nano-vectordb").setLevel(logging.WARNING)
    if len(documents) > 20 or len({doc.node_id for doc in documents}) != len(documents):
        raise ValueError("invalid local document set")
    adapters = LightRAGProviders(chat_provider, embedding_provider)
    embedding = await adapters.embedding_function()
    directory.mkdir(parents=True, exist_ok=True)
    async def complete(prompt, system_prompt=None, history_messages=None, **kwargs):
        if cancel is not None and cancel.is_set():
            raise RuntimeError("Indexação cancelada.")
        if checkpoint:
            await asyncio.to_thread(checkpoint)
        return await adapters.complete(prompt, system_prompt=system_prompt, history_messages=history_messages, **kwargs)
    rag = LightRAG(working_dir=str(directory), llm_model_func=complete,
                   embedding_func=embedding, chunk_token_size=256, chunk_overlap_token_size=32,
                   max_parallel_insert=1, llm_model_max_async=1, embedding_func_max_async=1,
                   entity_extract_max_gleaning=0)
    await rag.initialize_storages()
    try:
        current = {doc.node_id: doc.parsed.content_sha256 for doc in documents}
        for doc_id in sorted(previous):
            if cancel is not None and cancel.is_set():
                raise RuntimeError("Indexação cancelada.")
            if current.get(doc_id) != previous[doc_id]:
                result = await rag.adelete_by_doc_id(doc_id)
                if result.status not in ("success", "not_found"):
                    raise RuntimeError("Falha ao atualizar índice LightRAG.")
        changed = [doc for doc in documents if previous.get(doc.node_id) != doc.parsed.content_sha256]
        for position, doc in enumerate(changed, 1):
            if progress:
                progress("document", doc.name, position, len(changed))
            await rag.ainsert(doc.parsed.text, ids=doc.node_id, file_paths=doc.name)
            status = await rag.doc_status.get_by_id(doc.node_id)
            if not isinstance(status, dict) or status.get("status") != "processed":
                raise RuntimeError("LightRAG não concluiu a indexação da fonte.")
        if progress:
            progress("graph", None, len(changed), len(changed))
        raw_nodes = await rag.chunk_entity_relation_graph.get_all_nodes()
        raw_edges = await rag.chunk_entity_relation_graph.get_all_edges()
        if len(raw_nodes) > 2000 or len(raw_edges) > 5000:
            raise ValueError("Grafo excede o limite local.")
        ids = sorted({part for row in (*raw_nodes, *raw_edges)
                      for part in str(row.get("source_id", "")).split("<SEP>") if part})
        if len(ids) > 5000:
            raise ValueError("Grafo excede o limite de evidências locais.")
        rows = [await rag.text_chunks.get_by_id(key) for key in ids]
        chunk_map = {key: row for key, row in zip(ids, rows) if isinstance(row, dict)}
        sources = resolve_chunk_sources(chunk_map, {doc.node_id: doc.parsed for doc in documents})

        def evidence(row: dict) -> dict:
            resolved = resolve_graph_sources(str(row.get("source_id", "")), sources)
            return {"evidence": [asdict(span) for span in resolved.evidence],
                    "unresolved_sources": len(resolved.unresolved_chunk_ids)}

        nodes = [{"id": str(row["id"]), "label": str(row["id"]),
                  "entity_type": str(row.get("entity_type", "unknown")),
                  "description": str(row.get("description", "")), **evidence(row)}
                 for row in raw_nodes if isinstance(row, dict) and isinstance(row.get("id"), str)]
        edges = [{"source": row["source"], "target": row["target"],
                  "description": str(row.get("description", "")),
                  "keywords": str(row.get("keywords", "")),
                  "kind": "extracted_candidate", "origin": "lightrag",
                  "status": "candidate", **evidence(row)}
                 for row in raw_edges if isinstance(row, dict) and isinstance(row.get("source"), str)
                 and isinstance(row.get("target"), str)]
        # Semantic proximity is a candidate association only. Limit both the
        # candidate pool and degree so a large graph cannot become a hairball.
        comparable = sorted((node for node in nodes if node["evidence"]), key=lambda n: n["id"])[:100]
        if len(comparable) > 1:
            vectors = await adapters.embed([node["label"] for node in comparable])
            pairs = []
            for i in range(len(comparable)):
                for j in range(i + 1, len(comparable)):
                    score = float(vectors[i] @ vectors[j])
                    if score >= .84:
                        pairs.append((score, i, j))
            degrees: dict[int, int] = {}
            for score, i, j in sorted(pairs, key=lambda p: (-p[0], comparable[p[1]]["id"], comparable[p[2]]["id"])):
                if degrees.get(i, 0) >= 3 or degrees.get(j, 0) >= 3:
                    continue
                degrees[i] = degrees.get(i, 0) + 1
                degrees[j] = degrees.get(j, 0) + 1
                edges.append({"source": comparable[i]["id"], "target": comparable[j]["id"],
                              "description": "Similaridade entre embeddings; não afirma uma relação factual.",
                              "keywords": "", "kind": "semantic_similarity", "origin": "embedding",
                              "status": "candidate", "relevance": score,
                              "evidence": comparable[i]["evidence"] + comparable[j]["evidence"],
                              "unresolved_sources": 0})
        import networkx as nx
        community_graph = nx.Graph()
        community_graph.add_nodes_from(node["id"] for node in nodes)
        for edge in edges:
            if edge["source"] in community_graph and edge["target"] in community_graph and edge["source"] != edge["target"]:
                community_graph.add_edge(edge["source"], edge["target"], weight=max(.1, float(edge.get("relevance", 1))))
        groups = (nx.community.louvain_communities(community_graph, seed=0, weight="weight")
                  if community_graph.number_of_edges() else [{node} for node in community_graph.nodes])
        membership = {name: group for group, members in enumerate(sorted(groups, key=lambda group: min(group))) for name in members}
        for node in nodes:
            node["community"] = membership[node["id"]]
            node["tags"] = [node["entity_type"]] if node["entity_type"] != "unknown" else []
        return {"schema_version": 1, "documents": current, "nodes": nodes, "edges": edges,
                "semantic_truncated": sum(bool(node["evidence"]) for node in nodes) > 100}
    finally:
        await rag.finalize_storages()
