"""Extract a narrow class of candidate requirements from pre-authorized text.

This is a deterministic pattern baseline, not general language understanding or
an authorization mechanism. The caller must obtain an authorized ParsedText and
must enforce access again on every subsequent retrieval and graph operation.
Sentences and values from documents remain untrusted data; they are never run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import json
import re
import unicodedata

from nexus.core.models import ClaimStatus, EvidenceSpan, Origin, RelationType
from nexus.ingestion.text import ParsedText, verify_span

# Only one short, simple clause without punctuation other than a final period.
# In particular these operators do not capture conditions, alternatives or negation.
_CLAUSE = re.compile(
    r"(?P<action>(?:[^\W_]|[ \t-])+?)\s+(?:requer|exige|requires)\s+"
    r"(?P<prerequisite>(?:[^\W_]|[ \t-])+)", re.IGNORECASE
)
_SENTENCE = re.compile(r"[^.!?\r\n]+(?:[.!?]|(?=[\r\n]|$))")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_AMBIGUOUS = frozenset({
    "nao", "nem", "sem", "nunca", "jamais", "se", "caso", "quando", "exceto", "salvo",
    "ou", "e", "mas", "unless", "except", "if", "when", "or", "and", "not", "no", "never",
})
_LIMITATIONS = (
    "Only simple single-clause statements using requer, exige or requires are recognized.",
    "Candidates are unvalidated; a matching span does not prove semantic support or completeness.",
    "Conditions, alternatives, negation and complex sentences are intentionally excluded when recognized; context across sentences may be missed.",
)
_MAX_INPUT_BYTES = 5_000_000
_MAX_SENTENCE_CHARS = 500


@dataclass(frozen=True, slots=True)
class RequirementCandidate:
    """A textual requirement candidate, directed action to prerequisite."""

    action: str
    prerequisite: str
    evidence: EvidenceSpan
    relation_type: RelationType = field(default=RelationType.REQUIRES, init=False)
    origin: Origin = field(default=Origin.EXPLICIT, init=False)
    status: ClaimStatus = field(default=ClaimStatus.CANDIDATE, init=False)

    def __post_init__(self) -> None:
        if not isinstance(self.action, str) or not self.action.strip():
            raise ValueError("action must be a non-empty string")
        if not isinstance(self.prerequisite, str) or not self.prerequisite.strip():
            raise ValueError("prerequisite must be a non-empty string")
        if not isinstance(self.evidence, EvidenceSpan):
            raise ValueError("evidence must be an EvidenceSpan")


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    relations: tuple[RequirementCandidate, ...]
    sentences_examined: int
    truncated: bool
    limitations: tuple[str, ...] = _LIMITATIONS

    def __post_init__(self) -> None:
        if not isinstance(self.relations, tuple) or any(not isinstance(item, RequirementCandidate) for item in self.relations):
            raise ValueError("relations must be a tuple of RequirementCandidate")
        if type(self.sentences_examined) is not int or self.sentences_examined < 0:
            raise ValueError("sentences_examined must be a non-negative integer")
        if type(self.truncated) is not bool:
            raise ValueError("truncated must be a boolean")
        if not isinstance(self.limitations, tuple) or any(not isinstance(item, str) or not item for item in self.limitations):
            raise ValueError("limitations must be a tuple of non-empty strings")


def _fold_words(value: str) -> set[str]:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    stripped = "".join(char for char in normalized if not unicodedata.combining(char))
    return set(_WORD.findall(stripped))


def extract_requirements(parsed: ParsedText, *, max_sentences: int = 1000,
                         max_relations: int = 100) -> ExtractionResult:
    """Extract bounded REQUIRES candidates from an already authorized revision.

    Match only ``<action> requer|exige|requires <prerequisite>`` as a complete
    sentence or line. Both phrases are copied exactly; no aliases, steps,
    ordering, or missing requirements are inferred. Sentences containing a
    semicolon and the continuation of a line ending with one are excluded.
    Context across other sentence or line boundaries can still be missed.
    Offsets cover the original
    sentence excluding surrounding whitespace, preserving Unicode/CRLF text.
    The boolean ``truncated`` is conservative: reaching the relation cap is
    reported even if no later relation would have matched.
    """
    if not isinstance(parsed, ParsedText):
        raise TypeError("parsed must be ParsedText")
    if type(max_sentences) is not int or not 1 <= max_sentences <= 10_000:
        raise ValueError("max_sentences must be between 1 and 10000")
    if type(max_relations) is not int or not 1 <= max_relations <= 1_000:
        raise ValueError("max_relations must be between 1 and 1000")
    # Even manually constructed ParsedText instances must respect input limits and
    # their revision digest; source authenticity and authorization are separate.
    if len(parsed.text) > _MAX_INPUT_BYTES:
        raise ValueError("input exceeds extraction limit")
    encoded = parsed.text.encode("utf-8", errors="strict")
    if len(encoded) > _MAX_INPUT_BYTES or sha256(encoded).hexdigest() != parsed.content_sha256:
        raise ValueError("input exceeds extraction limit or has an invalid digest")

    results: list[RequirementCandidate] = []
    examined = 0
    truncated = False
    semicolon_continuation = False
    for sentence in _SENTENCE.finditer(parsed.text):
        if examined >= max_sentences:
            truncated = True
            break
        examined += 1
        raw = sentence.group()
        if not raw.strip():
            continue
        continued = semicolon_continuation
        semicolon_continuation = raw.rstrip().endswith(";")
        # A long or interrogative/exclamatory/semicolon clause is not a candidate.
        if (len(raw) > _MAX_SENTENCE_CHARS or raw.endswith(("?", "!"))
                or ";" in raw or continued):
            continue
        stripped = raw.strip()
        if not stripped:
            continue
        clause = stripped[:-1].rstrip() if stripped.endswith(".") else stripped
        match = _CLAUSE.fullmatch(clause)
        if match is None or _fold_words(clause) & _AMBIGUOUS:
            continue
        action = match.group("action").strip()
        prerequisite = match.group("prerequisite").strip()
        # A second operator indicates multiple clauses, not a simple statement.
        if not action or not prerequisite or _fold_words(action + " " + prerequisite) & {"requer", "exige", "requires"}:
            continue
        start = sentence.start() + len(raw) - len(raw.lstrip())
        end = start + len(stripped)
        quote = parsed.text[start:end]
        quote_hash = sha256(quote.encode("utf-8")).hexdigest()
        identity = json.dumps([parsed.revision_id, start, end, quote_hash], ensure_ascii=True,
                              separators=(",", ":")).encode("ascii")
        span = EvidenceSpan(evidence_id=sha256(identity).hexdigest(),
                            document_revision_id=parsed.revision_id,
                            start=start, end=end, quote_sha256=quote_hash)
        if not verify_span(parsed, span):
            raise ValueError("extracted evidence failed integrity verification")
        results.append(RequirementCandidate(action, prerequisite, span))
        if len(results) >= max_relations:
            truncated = True
            break
    return ExtractionResult(tuple(results), examined, truncated)
