"""Detect narrow, literal opposing statements in a pre-authorized corpus.

Only a candidate discrepancy is produced. Source authority, applicability,
version, semantic support, and access are not resolved by this module.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re

from nexus.atlas.extraction import _AMBIGUOUS, _fold_words
from nexus.core.models import EvidenceSpan
from nexus.ingestion.text import ParsedText, verify_span

_SENTENCE = re.compile(r"[^.!?\r\n]+(?:[.!?]|(?=[\r\n]|$))")
_SIMPLE = r"(?:[^\W_]|[ \t-])+"
_CLAIM = re.compile(rf"(?P<action>{_SIMPLE}?)\s+(?P<negation>não\s+)?"
                    rf"(?P<verb>requer|exige|requires)\s+(?P<requirement>{_SIMPLE})", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class LiteralConflictCandidate:
    action: str
    prerequisite: str
    operator: str
    positive: EvidenceSpan
    negative: EvidenceSpan
    status: str = "candidate"


@dataclass(frozen=True, slots=True)
class ConflictExtraction:
    conflicts: tuple[LiteralConflictCandidate, ...]
    sentences_examined: int
    truncated: bool


def detect_literal_conflicts(documents: tuple[ParsedText, ...], *, max_sentences: int = 1000,
                             max_claims: int = 100, max_conflicts: int = 50) -> ConflictExtraction:
    """Compare only exact opposing single-clause statements from distinct revisions.

    Inputs must already be authorized. Conditions, alternatives, semicolon
    contexts and ambiguous clauses are discarded. The result does not decide
    whether two source statements genuinely conflict in scope or time.
    """
    if not isinstance(documents, tuple) or len(documents) > 20 or any(not isinstance(d, ParsedText) for d in documents):
        raise ValueError("invalid documents")
    for value, maximum in ((max_sentences, 10000), (max_claims, 1000), (max_conflicts, 1000)):
        if type(value) is not int or not 1 <= value <= maximum:
            raise ValueError("invalid extraction limit")
    if len({d.revision_id for d in documents}) != len(documents):
        raise ValueError("duplicate revision")
    claims = {}
    examined = count = 0
    truncated = False
    for doc in documents:
        data = doc.text.encode("utf-8", errors="strict")
        if len(data) > 5_000_000 or sha256(data).hexdigest() != doc.content_sha256:
            raise ValueError("invalid source")
        continuation = False
        for sentence in _SENTENCE.finditer(doc.text):
            if examined >= max_sentences or count >= max_claims:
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
            match = _CLAIM.fullmatch(clause)
            if not match:
                continue
            action, target = match.group("action").strip(), match.group("requirement").strip()
            if not action or not target or _fold_words(action + " " + target) & (_AMBIGUOUS | {"requer", "exige", "requires"}):
                continue
            start = sentence.start() + len(raw) - len(raw.lstrip())
            end = start + len(quote)
            digest = sha256(quote.encode("utf-8")).hexdigest()
            identity = json.dumps([doc.revision_id, start, end, digest], ensure_ascii=True,
                                  separators=(",", ":")).encode("ascii")
            span = EvidenceSpan(sha256(identity).hexdigest(), doc.revision_id, start, end, digest)
            if not verify_span(doc, span):
                raise ValueError("invalid evidence")
            key = (action, target, match.group("verb").casefold())
            positive, negative = claims.setdefault(key, ([], []))
            (negative if match.group("negation") else positive).append(span)
            count += 1
        if truncated:
            break
    conflicts = []
    for (action, target, verb), (positive, negative) in claims.items():
        for yes in positive:
            for no in negative:
                if yes.document_revision_id == no.document_revision_id:
                    continue
                if len(conflicts) >= max_conflicts:
                    return ConflictExtraction(tuple(conflicts), examined, True)
                conflicts.append(LiteralConflictCandidate(action, target, verb, yes, no))
    return ConflictExtraction(tuple(conflicts), examined, truncated)
