"""Conservative conditional requirement candidates from pre-authorized text.

No ACL or semantic validation. Conditions are inert strings and alternatives
are not assumed exclusive. Nothing produced here is executable or validated.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re

from nexus.core.models import EvidenceSpan
from nexus.ingestion.text import ParsedText, verify_span
from nexus.atlas.extraction import _fold_words

_MAX_INPUT_BYTES = 5_000_000
_SENTENCE = re.compile(r"[^.!?\r\n]+(?:[.!?]|(?=[\r\n]|$))")
_SIMPLE = r"(?:[^\W_]|[ \t-])+"
_CONDITIONAL = re.compile(
    rf"(?P<marker>se|caso|exceto se|salvo se)\s+(?P<condition>{_SIMPLE}?),\s*"
    rf"(?P<action>{_SIMPLE}?)\s+(?:requer|exige|requires)\s+(?P<requirement>{_SIMPLE})",
    re.IGNORECASE,
)
_ALTERNATIVE = re.compile(
    rf"(?P<action>{_SIMPLE}?)\s+(?:requer|exige|requires)\s+"
    rf"(?P<left>{_SIMPLE}?)\s+ou\s+(?P<right>{_SIMPLE})", re.IGNORECASE,
)
_AMBIGUOUS = frozenset({"nao", "nem", "sem", "nunca", "jamais", "se", "caso", "quando", "exceto", "salvo", "ou", "e", "mas", "if", "unless", "not", "or", "and", "requires", "requer", "exige"})


@dataclass(frozen=True, slots=True)
class ConditionalRequirement:
    action: str
    prerequisites: tuple[str, ...]
    guard_text: str | None
    guard_marker: str | None
    evidence: EvidenceSpan
    status: str = "candidate"


@dataclass(frozen=True, slots=True)
class ConditionalExtraction:
    candidates: tuple[ConditionalRequirement, ...]
    sentences_examined: int
    truncated: bool


def extract_conditional_requirements(parsed: ParsedText, *, max_sentences: int = 1000,
                                     max_candidates: int = 100) -> ConditionalExtraction:
    """Match a small grammar with a single guard or an explicit OR.

    The exact full sentence is the evidence. A guard prefixed by 'exceto se' or
    'salvo se' is preserved as an exception marker; no truth evaluation or
    relationship between documents is inferred. Complex and ambiguous clauses
    are omitted, so absence is not evidence of absence.
    """
    if not isinstance(parsed, ParsedText):
        raise TypeError("parsed must be ParsedText")
    if type(max_sentences) is not int or not 1 <= max_sentences <= 10000:
        raise ValueError("invalid sentence limit")
    if type(max_candidates) is not int or not 1 <= max_candidates <= 1000:
        raise ValueError("invalid candidate limit")
    data = parsed.text.encode("utf-8", errors="strict")
    if len(data) > _MAX_INPUT_BYTES or sha256(data).hexdigest() != parsed.content_sha256:
        raise ValueError("invalid or oversized source")
    candidates = []
    examined = 0
    truncated = False
    continuation = False
    for sentence in _SENTENCE.finditer(parsed.text):
        if examined >= max_sentences:
            truncated = True
            break
        examined += 1
        raw = sentence.group()
        if not raw.strip():
            continue
        prior = continuation
        continuation = raw.rstrip().endswith(";")
        if len(raw) > 500 or raw.endswith(("?", "!")) or ";" in raw or prior:
            continue
        quote = raw.strip()
        clause = quote[:-1].rstrip() if quote.endswith(".") else quote
        match = _CONDITIONAL.fullmatch(clause)
        if match:
            condition = match.group("condition").strip()
            action = match.group("action").strip()
            values = (match.group("requirement").strip(),)
            marker = match.group("marker").casefold()
            if _fold_words(" ".join((condition, action, *values))) & _AMBIGUOUS:
                continue
        else:
            match = _ALTERNATIVE.fullmatch(clause)
            if not match:
                continue
            condition = marker = None
            action = match.group("action").strip()
            values = (match.group("left").strip(), match.group("right").strip())
            if _fold_words(" ".join((action, *values))) & _AMBIGUOUS:
                continue
        if not action or any(not value for value in values) or condition == "":
            continue
        start = sentence.start() + len(raw) - len(raw.lstrip())
        end = start + len(quote)
        digest = sha256(quote.encode("utf-8")).hexdigest()
        identity = json.dumps([parsed.revision_id, start, end, digest], ensure_ascii=True,
                              separators=(",", ":")).encode("ascii")
        span = EvidenceSpan(sha256(identity).hexdigest(), parsed.revision_id, start, end, digest)
        if not verify_span(parsed, span):
            raise ValueError("candidate evidence failed verification")
        candidates.append(ConditionalRequirement(action, values, condition, marker, span))
        if len(candidates) >= max_candidates:
            truncated = True
            break
    return ConditionalExtraction(tuple(candidates), examined, truncated)
