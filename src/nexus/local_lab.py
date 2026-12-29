"""Bounded, single-user lexical experiment over caller-provided text.

This is not an authorization boundary or an implementation of Atlas/ProcessRAG.
The caller must be authorized to access every document in this in-memory corpus.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from collections import Counter
from hashlib import sha256
import math
import json
import re
from heapq import nsmallest
from time import perf_counter
from uuid import UUID, uuid4

from nexus.ingestion.text import ParsedText, parse_utf8, verify_span
from nexus.atlas import extract_requirements
from nexus.core.models import EvidenceSpan
from nexus.atlas.reference_index import KnowledgeUnit, ReferenceIndex, extract_aliases

MAX_DOCUMENTS = 20
MAX_DOCUMENT_BYTES = 200_000
MAX_TOTAL_BYTES = 1_000_000
MAX_QUERY_CHARS = 1000
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)

DEMO = (
    ("rh.md", "# Vínculo\nO RH registra o vínculo ativo antes da criação da conta corporativa.\n"),
    ("ti.md", "# Acesso\nA criação da conta corporativa requer aprovação do gestor.\n"),
    ("seguranca.md", "# Segurança\nApós criar a conta corporativa, configure MFA antes da ativação.\n"),
    ("compras.md", "# Compras\nPedidos de compra exigem análise de orçamento pelo setor financeiro.\n"),
    ("reembolso.md", "# Reembolso\nO colaborador apresenta comprovantes para solicitar reembolso.\n"),
)


@dataclass(frozen=True, slots=True)
class Document:
    name: str
    parsed: ParsedText
    node_id: str


class LocalLab:
    """An ephemeral corpus; ingestion and queries are executed synchronously."""

    def __init__(self) -> None:
        self._documents: list[Document] = []
        self._reference_index = ReferenceIndex()

    def add(self, name: str, text: str, *, node_id: str | None = None) -> dict:
        if not isinstance(name, str) or not name.strip() or len(name) > 200:
            raise ValueError("Nome inválido (máximo de 200 caracteres).")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("O documento precisa conter texto.")
        try:
            node_id = str(UUID(node_id)) if node_id is not None else str(uuid4())
        except (ValueError, TypeError, AttributeError):
            raise ValueError("Identificador de documento inválido.") from None
        if any(doc.node_id == node_id for doc in self._documents):
            raise ValueError("Identificador de documento duplicado.")
        data = text.encode("utf-8")
        if len(data) > MAX_DOCUMENT_BYTES:
            raise ValueError("Documento excede 200.000 bytes.")
        if len(self._documents) >= MAX_DOCUMENTS or sum(len(d.parsed.text.encode('utf-8')) for d in self._documents) + len(data) > MAX_TOTAL_BYTES:
            raise ValueError("Limite do workspace atingido (20 documentos ou 1.000.000 bytes).")
        # Distinct documents with identical bytes still get distinct revision IDs.
        revision = sha256((str(len(self._documents)) + "\0" + name + "\0" + sha256(data).hexdigest()).encode()).hexdigest()
        parsed = parse_utf8(data, revision_id=revision, max_bytes=MAX_DOCUMENT_BYTES, max_chunk_chars=500)
        self._documents.append(Document(name, parsed, node_id))
        self._reference_index.upsert(KnowledgeUnit(node_id, name, text, extract_aliases(text)))
        return {"name": name, "node_id": node_id, "revision_id": revision, "bytes": len(data), "chunks": len(parsed.chunks)}

    def load_demo(self) -> None:
        """Replace the current in-memory corpus with the declared synthetic set."""
        replacement = LocalLab()
        for name, text in DEMO:
            replacement.add(name, text)
        self._documents = replacement._documents
        self._reference_index = replacement._reference_index

    def documents(self) -> list[dict]:
        return [{"name": d.name, "node_id": d.node_id, "revision_id": d.parsed.revision_id,
                 "bytes": len(d.parsed.text.encode("utf-8")), "chunks": len(d.parsed.chunks)}
                for d in self._documents]

    def atlas_snapshot(self) -> dict:
        """Return bounded actual excerpts and candidate relations for local inspection."""
        result = self.requirement_candidates()
        fragments = []
        truncated = False
        for doc in self._documents:
            chunks = [chunk for chunk in doc.parsed.chunks if chunk.text.strip()]
            truncated = truncated or len(chunks) > 8
            for chunk in chunks[:8]:
                fragments.append({"document": doc.name, "text": chunk.text,
                                  "span": asdict(chunk.evidence)})
        result["fragments"] = fragments
        result["fragments_truncated"] = truncated
        # The index is built only from this local, pre-authorized corpus.
        index = self._reference_index
        by_id = {doc.node_id: doc for doc in self._documents}
        explicit_links = []
        unresolved_references = []
        for doc in self._documents:
            for ref in index.references[doc.node_id]:
                target_id = index.resolve(ref.target, source_id=doc.node_id)
                quote_hash = sha256(ref.text.encode("utf-8")).hexdigest()
                identity = json.dumps([doc.parsed.revision_id, ref.start, ref.end, quote_hash],
                                      ensure_ascii=True, separators=(",", ":")).encode("ascii")
                span = EvidenceSpan(evidence_id=sha256(identity).hexdigest(),
                                    document_revision_id=doc.parsed.revision_id,
                                    start=ref.start, end=ref.end, quote_sha256=quote_hash)
                if target_id is None:
                    unresolved_references.append({"source_id": doc.node_id, "target": ref.target,
                                                  "target_key": index.pending_key(doc.node_id, ref.target),
                                                  "document": doc.name, "text": ref.text,
                                                  "reference": ref.text, "span": asdict(span)})
                    continue
                target = by_id[target_id]
                explicit_links.append({"source_id": doc.node_id, "target_id": target_id,
                                       "source_revision_id": doc.parsed.revision_id,
                                       "target_revision_id": target.parsed.revision_id,
                                       "document": doc.name, "text": ref.text,
                                       "reference": ref.text, "span": asdict(span)})
        result["explicit_links"] = explicit_links[:100]
        result["explicit_links_truncated"] = len(explicit_links) > 100
        result["unresolved_references"] = unresolved_references[:100]
        result["unresolved_references_truncated"] = len(unresolved_references) > 100
        result["resolved_links"] = {source: dict(targets) for source, targets in index.resolved_links.items()}
        result["unresolved_links"] = {source: dict(targets) for source, targets in index.unresolved_links.items()}
        result["backlinks"] = {target: dict(sources) for target, sources in index.backlinks.items()}
        result["document_links"] = []
        result["document_links_truncated"] = False
        return result

    def requirement_candidates(self) -> dict:
        """Inspect narrow textual candidates, never validated policy or a graph."""
        remaining_sentences, remaining_relations = 1000, 100
        candidates = []
        truncated = False
        examined = 0
        for doc in self._documents:
            if not remaining_sentences or not remaining_relations:
                truncated = True
                break
            extraction = extract_requirements(doc.parsed, max_sentences=remaining_sentences,
                                              max_relations=remaining_relations)
            examined += extraction.sentences_examined
            remaining_sentences -= extraction.sentences_examined
            remaining_relations -= len(extraction.relations)
            truncated = truncated or extraction.truncated
            for candidate in extraction.relations:
                span = candidate.evidence
                candidates.append({"document": doc.name, "action": candidate.action,
                                   "prerequisite": candidate.prerequisite,
                                   "relation_type": candidate.relation_type.value,
                                   "status": candidate.status.value, "origin": candidate.origin.value,
                                   "text": doc.parsed.text[span.start:span.end], "span": asdict(span)})
        return {"candidates": candidates, "documents": self.documents(),
                "sentences_examined": examined, "truncated": truncated,
                "limitations": ["Reconhece somente frases simples com requer, exige ou requires; não cobre todos os requisitos.",
                                "Correspondências são candidatas não validadas, sem verificação semântica, ordem ou grafo."]}

    def search_requirement_neighbors(self, query: str, *, limit: int = 20,
                                     max_hops: int = 2,
                                     seed_spans: tuple[EvidenceSpan, ...] = ()) -> dict:
        """Explore candidate requirements in a fully pre-authorized corpus.

        Lexical chunks and optional verified source spans seed the search; edges sharing an exactly equal endpoint
        are explored in either direction. A hop is one transition between
        candidate edges, not a new inferred relation. This is an isolated local
        experiment, not an authorized graph store or a process reconstruction.
        """
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("O limite deve estar entre 1 e 20.")
        if type(max_hops) is not int or not 0 <= max_hops <= 5:
            raise ValueError("O limite de saltos deve estar entre 0 e 5.")
        if not isinstance(seed_spans, tuple) or len(seed_spans) > 20:
            raise ValueError("Sementes inválidas ou acima do limite.")
        parsed_by_revision = {doc.parsed.revision_id: doc.parsed for doc in self._documents}
        for span in seed_spans:
            if not isinstance(span, EvidenceSpan):
                raise ValueError("Semente inválida.")
            parsed = parsed_by_revision.get(span.document_revision_id)
            if parsed is None or not verify_span(parsed, span):
                raise ValueError("Semente não pertence ao corpus ou falhou a verificação.")
        seeds = self.search(query, limit=20)
        extracted = self.requirement_candidates()
        candidates = extracted["candidates"]
        lexical_spans = [result["span"] for result in seeds["results"]]
        all_spans = lexical_spans + [asdict(span) for span in seed_spans]
        frontier = [i for i, candidate in enumerate(candidates)
                    if any(candidate["span"]["document_revision_id"] == span["document_revision_id"]
                           and candidate["span"]["start"] < span["end"]
                           and span["start"] < candidate["span"]["end"]
                           for span in all_spans)]
        visited: set[int] = set()
        results = []
        # The lexical API returns at most 20 chunks without a total count;
        # hitting the cap is conservatively treated as potentially incomplete.
        truncated = extracted["truncated"] or len(lexical_spans) == 20 or len(seed_spans) == 20
        for depth in range(max_hops + 1):
            current = [i for i in frontier if i not in visited]
            if not current:
                break
            remaining = limit - len(results)
            if len(current) > remaining:
                truncated = True
            for i in current[:remaining]:
                visited.add(i)
                results.append({**candidates[i], "hops_from_seed": depth})
            if len(current) > remaining:
                break
            labels = {label for i in current for label in
                      (candidates[i]["action"], candidates[i]["prerequisite"])}
            frontier = [i for i, candidate in enumerate(candidates)
                        if i not in visited and
                        (candidate["action"] in labels or candidate["prerequisite"] in labels)]
            if depth == max_hops and frontier:
                truncated = True
        return {"query": query, "results": results, "status": "partial" if results else "not_found",
                "truncated": truncated, "max_hops": max_hops, "seed_chunk_limit": 20,
                "lexical_seed_count": len(lexical_spans),
                "sentences_examined": extracted["sentences_examined"],
                "limitations": ["Busca local sobre corpus integralmente pré-autorizado; não aplica ACL.",
                                "Até 20 trechos lexicais e 20 spans adicionais verificados iniciam a busca; limites podem omitir sementes.",
                                "Arestas são candidatas não validadas; igualdade textual não prova identidade ou suporte semântico.",
                                "A expansão não infere ordem, relações transitivas, suficiência ou conflitos."]}

    def search(self, query: str, limit: int = 5, *, strategy: str = "lexical_overlap") -> dict:
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
            raise ValueError("Consulta inválida (máximo de 1.000 caracteres).")
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("O limite deve estar entre 1 e 20.")
        if strategy not in ("lexical_overlap", "bm25"):
            raise ValueError("Estratégia de busca desconhecida.")
        started = perf_counter()
        terms = set(TOKEN.findall(query.casefold()))
        # Statistics are computed exclusively from this already-authorized local
        # corpus. In a multi-user service this is not an authorization adapter.
        # Keep only query-term counts for matching chunks. All chunks, including
        # non-matches, still contribute to BM25 corpus size and average length.
        matches = []
        count = total_length = 0
        frequencies: Counter[str] = Counter()
        for doc in self._documents:
            for chunk in doc.parsed.chunks:
                words = Counter()
                length = 0
                for token in TOKEN.finditer(chunk.text.casefold()):
                    length += 1
                    if token.group() in terms:
                        words[token.group()] += 1
                count += 1
                total_length += length
                if words:
                    frequencies.update(words.keys())
                    matches.append((doc, chunk, words, length))
        average_length = total_length / count if count else 0

        def ranked_matches():
            for doc, chunk, words, length in matches:
                overlap = sorted(words)
                if strategy == "bm25":
                    # Okapi BM25, k1=1.2, b=0.75, applied to individual chunks.
                    score = sum(math.log(1 + (count - frequencies[t] + 0.5) / (frequencies[t] + 0.5)) *
                                (words[t] * 2.2) / (words[t] + 1.2 * (0.25 + 0.75 * length / average_length))
                                for t in overlap)
                else:
                    score = len(overlap)
                yield (score, doc, chunk, overlap)

        top = nsmallest(limit, ranked_matches(),
                        key=lambda item: (-item[0], item[1].name, item[2].evidence.start,
                                          item[2].evidence.document_revision_id))
        results = [{"document": doc.name, "text": chunk.text, "span": asdict(chunk.evidence),
                    "matched_terms": overlap, "score": round(score, 6)}
                   for score, doc, chunk, overlap in top
                   if verify_span(doc.parsed, chunk.evidence)]
        return {"strategy": strategy, "query": query, "results": results,
                "latency_ms": round((perf_counter() - started) * 1000, 3),
                "status": "partial" if results else "not_found",
                "limitations": ["Busca lexical por termos exatos; relevância e suficiência não são verificadas.",
                                "A busca não reconstrói grafo, processos, conflitos nem gera síntese."]}
