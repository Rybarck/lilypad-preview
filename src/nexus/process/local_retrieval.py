"""Local procedural evidence exploration over a fully pre-authorized corpus.

Experimental only: not an authorization boundary, EvidenceBundle or complete
ProcessRAG. The caller must already be authorized to access the entire corpus.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from nexus.core.models import EvidenceSpan
from nexus.ingestion.text import verify_span
from nexus.local_lab import LocalLab
from nexus.process.conditional_extraction import extract_conditional_requirements
from nexus.process.conflicts import detect_literal_conflicts


@dataclass(frozen=True, slots=True)
class LocalEvidence:
    document: str
    text: str
    span: EvidenceSpan


@dataclass(frozen=True, slots=True)
class LocalRequirement:
    action: str
    prerequisite: str
    evidence: LocalEvidence
    hops_from_seed: int
    relation_type: str = "REQUIRES"
    status: str = "candidate"


@dataclass(frozen=True, slots=True)
class LocalConditionalRequirement:
    action: str
    prerequisites: tuple[str, ...]
    guard_text: str | None
    guard_marker: str | None
    evidence: LocalEvidence
    status: str = "candidate"


@dataclass(frozen=True, slots=True)
class LocalConflict:
    action: str
    prerequisite: str
    positive: LocalEvidence
    negative: LocalEvidence
    status: str = "candidate"


@dataclass(frozen=True, slots=True)
class LocalTraceEvent:
    stage: str
    result_count: int
    detail: str


@dataclass(frozen=True, slots=True)
class LocalProceduralResult:
    query: str
    status: str
    baseline: tuple[LocalEvidence, ...]
    requirements: tuple[LocalRequirement, ...]
    gaps: tuple[str, ...]
    truncated: bool
    trace: tuple[LocalTraceEvent, ...]
    conditional_requirements: tuple[LocalConditionalRequirement, ...] = ()
    conflicts: tuple[LocalConflict, ...] = ()

    def to_dict(self) -> dict:
        """Return JSON-compatible data, including original span identifiers."""
        return asdict(self)


def explore_local_requirements(lab: LocalLab, query: str, *, limit: int = 5,
                               max_hops: int = 2,
                               seed_spans: tuple[EvidenceSpan, ...] = ()) -> LocalProceduralResult:
    """Explore actual textual candidates; no ordering or policy is inferred.

    The expansion uses up to 20 lexical seed chunks independently of limit,
    plus up to 20 verified spans supplied by the caller.
    Each source span is verified against its revision. Joins use exact labels.
    """
    if not isinstance(lab, LocalLab):
        raise ValueError("invalid local lab")
    baseline = lab.search(query, limit=limit, strategy="bm25")
    expanded = lab.search_requirement_neighbors(query, limit=limit, max_hops=max_hops,
                                                seed_spans=seed_spans)
    docs = {doc.parsed.revision_id: doc for doc in lab._documents}

    def evidence(item: dict) -> LocalEvidence:
        span = EvidenceSpan(**item["span"])
        doc = docs.get(span.document_revision_id)
        if (doc is None or item["document"] != doc.name or not verify_span(doc.parsed, span)
                or item["text"] != doc.parsed.text[span.start:span.end]):
            raise ValueError("source evidence failed verification")
        return LocalEvidence(doc.name, item["text"], span)

    sources = tuple(evidence(item) for item in baseline["results"])
    requirements = tuple(LocalRequirement(item["action"], item["prerequisite"], evidence(item),
                                          item["hops_from_seed"])
                         for item in expanded["results"])
    # Restrict candidates to source spans actually selected by the baseline or
    # supplied and verified as seeds; no entire-corpus relevance is presumed.
    selected_spans = tuple(source.span for source in sources) + seed_spans
    conditional = []
    examined = 0
    conditional_truncated = False
    for revision_id in dict.fromkeys(span.document_revision_id for span in selected_spans):
        doc = docs[revision_id]
        if examined >= 1000 or len(conditional) >= limit:
            conditional_truncated = True
            break
        extraction = extract_conditional_requirements(doc.parsed, max_sentences=1000 - examined,
                                                       max_candidates=100)
        examined += extraction.sentences_examined
        conditional_truncated = conditional_truncated or extraction.truncated
        for item in extraction.candidates:
            span = item.evidence
            if not any(seed.document_revision_id == revision_id and span.start < seed.end and seed.start < span.end
                       for seed in selected_spans):
                continue
            if len(conditional) >= limit:
                conditional_truncated = True
                break
            quote = doc.parsed.text[span.start:span.end]
            conditional.append(LocalConditionalRequirement(item.action, item.prerequisites, item.guard_text,
                                                           item.guard_marker, LocalEvidence(doc.name, quote, span)))
    # A literal pair may involve another document, but is reported only when
    # one side overlaps a retrieved/verified seed. This operates exclusively on
    # the fully pre-authorized local corpus and is not a protected graph search.
    conflict_result = detect_literal_conflicts(tuple(doc.parsed for doc in lab._documents))
    conflicts = []
    conflict_truncated = conflict_result.truncated
    for item in conflict_result.conflicts:
        if not any(span.document_revision_id == seed.document_revision_id and
                   span.start < seed.end and seed.start < span.end
                   for span in (item.positive, item.negative) for seed in selected_spans):
            continue
        if len(conflicts) >= limit:
            conflict_truncated = True
            break
        def materialize(span: EvidenceSpan) -> LocalEvidence:
            doc = docs[span.document_revision_id]
            return evidence({"document": doc.name, "text": doc.parsed.text[span.start:span.end],
                             "span": asdict(span)})
        conflicts.append(LocalConflict(item.action, item.prerequisite,
                                       materialize(item.positive), materialize(item.negative)))
    gaps = ["A extração é limitada; não foi verificada a completude do processo.",
            "Conflitos não literais, condições, exceções e ordem não foram avaliados."]
    if not requirements and not conditional:
        gaps.append("Nenhum requisito candidato foi encontrado para esta consulta.")
    if conflict_truncated:
        gaps.append("A identificação de conflitos atingiu um limite e pode ter omitido candidatos.")
    if conditional_truncated:
        gaps.append("A extração condicional atingiu um limite e pode ter omitido candidatos.")
    if expanded["truncated"]:
        gaps.append("A expansão ou extração atingiu um limite e pode ter omitido candidatos.")
    if len(sources) == limit:
        gaps.append("A baseline atingiu o limite de resultados e pode ter omitido trechos.")
    trace = (LocalTraceEvent("bm25", len(sources), f"Limite de resultados: {limit}."),
             LocalTraceEvent("lexical_seed_search", expanded["lexical_seed_count"],
                             "Busca lexical de sementes; até 20 trechos."),
             LocalTraceEvent("candidate_expansion", len(requirements),
                             f"Até {max_hops} saltos; {expanded['sentences_examined']} sentenças examinadas."),
             LocalTraceEvent("conditional_extraction", len(conditional),
                             f"{examined} sentenças examinadas em fontes selecionadas."),
             LocalTraceEvent("literal_conflict_scan", len(conflicts),
                             f"{conflict_result.sentences_examined} sentenças examinadas no corpus local."))
    return LocalProceduralResult(query, "partial" if sources or requirements or conditional or conflicts else "not_found",
                                 sources, requirements, tuple(gaps), expanded["truncated"] or conditional_truncated or conflict_truncated, trace, tuple(conditional), tuple(conflicts))
