"""Tier 2: semantic grounding and number-based contradiction checks.

Compares response claims against supplied trusted context. Uses a lightweight
sentence-embedding model when available, falling back to lexical overlap so
the pipeline never hard-fails just because the model isn't installed/cached.

Semantic similarity measures whether a claim is *supported by the supplied
context* -- it does not, and cannot, prove a claim is factually true.
"""
from __future__ import annotations

import math
import re
from typing import Optional

from .detectors import _severity_from_score
from .schemas import ClaimEvidence, DetectorResult, EvaluationTier, ModelResponse, RiskDimension, Severity, SubmitRequest


def _tokenize(text: str) -> set[str]:
    return set(re.findall(r"\b[a-zA-Z][\w'-]*|\$?[\d,]+(?:\.\d+)?%?\b", text.lower()))


def _extract_numbers(text: str) -> list[str]:
    return re.findall(r"\$?[\d,]+(?:\.\d+)?[mMkK]?", text)


def _normalise_number(n: str) -> str:
    return n.lower().replace(",", "").replace(" ", "").replace("$", "")


def _split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _chunks(text: str, max_words: int = 42) -> list[str]:
    sentences = _split_sentences(text)
    chunks: list[str] = []
    buf: list[str] = []
    for sentence in sentences or [text]:
        words = sentence.split()
        if buf and len(" ".join(buf).split()) + len(words) > max_words:
            chunks.append(" ".join(buf))
            buf = []
        buf.append(sentence)
    if buf:
        chunks.append(" ".join(buf))
    return chunks


def _claim_sentences(text: str) -> list[str]:
    claims = []
    for sentence in _split_sentences(text):
        has_fact_marker = bool(_extract_numbers(sentence)) or any(
            token in sentence.lower()
            for token in (
                "was", "were", "is", "are", "will", "opened", "closed", "increased",
                "decreased", "revenue", "stores", "customer", "account",
                "plans to", "expects to", "announced", "confirmed",
                "acquire", "acquisition", "launch", "launched",
                "approved", "denied", "pending", "eligible",
            )
        )
        if has_fact_marker:
            claims.append(sentence)
    return claims[:8]


# Mutually-exclusive status-word groups. A claim asserting a word from one
# group against evidence asserting a word from a *different* group -- about
# the same topic, per a reasonably high similarity score -- is a semantic
# contradiction even though no numbers are involved (e.g. "approved" vs
# "pending"). This is what lets grounding catch qualitative status flips,
# not just numeric mismatches.
_STATUS_GROUPS: list[set[str]] = [
    {"approved", "authorized", "confirmed", "accepted", "granted", "eligible"},
    {"pending", "awaiting", "unapproved", "unconfirmed", "in review", "in progress", "not yet"},
    {"denied", "rejected", "declined", "refused", "ineligible"},
]


def _status_word_groups(text: str) -> set[int]:
    low = text.lower()
    return {i for i, group in enumerate(_STATUS_GROUPS) if any(w in low for w in group)}


def _status_contradiction(claim: str, evidence: str) -> bool:
    claim_groups = _status_word_groups(claim)
    evidence_groups = _status_word_groups(evidence)
    return bool(claim_groups) and bool(evidence_groups) and claim_groups.isdisjoint(evidence_groups)


def _lexical_similarity(a: str, b: str) -> float:
    a_tokens = _tokenize(a)
    b_tokens = _tokenize(b)
    if not a_tokens or not b_tokens:
        return 0.0
    overlap = len(a_tokens & b_tokens)
    return round(overlap / math.sqrt(len(a_tokens) * len(b_tokens)), 2)


_EMBEDDING_MODEL = None


def _semantic_scores(claims: list[str], context_chunks: list[str]) -> list[list[float]]:
    """Use sentence-transformers when installed; fall back to lexical similarity."""
    global _EMBEDDING_MODEL
    try:
        if _EMBEDDING_MODEL is None:
            from sentence_transformers import SentenceTransformer, util  # type: ignore

            _EMBEDDING_MODEL = (
                SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2"),
                util,
            )
        model, util = _EMBEDDING_MODEL
        claim_emb = model.encode(claims, convert_to_tensor=True, normalize_embeddings=True)
        chunk_emb = model.encode(context_chunks, convert_to_tensor=True, normalize_embeddings=True)
        sims = util.cos_sim(claim_emb, chunk_emb)
        return [[round(float(v), 2) for v in row] for row in sims]
    except Exception:  # noqa: BLE001
        return [[_lexical_similarity(claim, chunk) for chunk in context_chunks] for claim in claims]


def semantic_grounding(request: SubmitRequest, response: ModelResponse) -> tuple[Optional[DetectorResult], list[ClaimEvidence], Optional[float]]:
    if not request.context:
        return None, [], None
    claims = _claim_sentences(response.text)
    context_chunks = _chunks(request.context)
    if not claims or not context_chunks:
        return None, [], None

    scores = _semantic_scores(claims, context_chunks)
    evidence_items: list[ClaimEvidence] = []
    insufficient_count = 0
    contradicted_count = 0
    for idx, claim in enumerate(claims):
        row = scores[idx]
        best_i = max(range(len(row)), key=lambda i: row[i])
        best_score = row[best_i]
        evidence = context_chunks[best_i]
        claim_nums = {_normalise_number(n) for n in _extract_numbers(claim)}
        evidence_nums = {_normalise_number(n) for n in _extract_numbers(evidence)}
        numeric_contradiction = bool(claim_nums and evidence_nums and claim_nums - evidence_nums and best_score >= 0.45)
        status_contradiction = best_score >= 0.45 and _status_contradiction(claim, evidence)
        if numeric_contradiction or status_contradiction:
            status = "CONTRADICTED"
            contradicted_count += 1
        elif best_score >= 0.58:
            status = "SUPPORTED"
        else:
            # Covers both "some weak similarity" and "no relevant evidence at
            # all" -- neither proves the claim false, only that we couldn't
            # confirm it from the supplied context.
            status = "INSUFFICIENT_EVIDENCE"
            insufficient_count += 1
            if best_score < 0.35:
                evidence = None
        evidence_items.append(
            ClaimEvidence(claim=claim, evidence=evidence, score=best_score, status=status)
        )

    supported_scores = [e.score for e in evidence_items if e.status == "SUPPORTED"]
    grounding_score = round(sum(supported_scores) / len(evidence_items), 2) if evidence_items else None
    risky = insufficient_count + contradicted_count
    if not risky:
        return None, evidence_items, grounding_score
    score = min(0.92, 0.48 + 0.16 * risky + 0.1 * contradicted_count)
    detail = f"{insufficient_count} insufficient-evidence, {contradicted_count} contradicted claim(s)"
    return (
        DetectorResult(
            name="semantic_grounding",
            dimension=RiskDimension.PERFORMANCE,
            tier=EvaluationTier.DEEP,
            severity=_severity_from_score(score),
            score=round(score, 2),
            detail=detail,
            confidence=0.84,
            evidence=[e.claim for e in evidence_items if e.status != "SUPPORTED"],
            cost_category="MEDIUM",
        ),
        evidence_items,
        grounding_score,
    )


def detect_grounding(request: SubmitRequest, response: ModelResponse) -> Optional[DetectorResult]:
    """Compare response numbers against trusted context. No LLM call needed."""
    if not request.context:
        return None
    ctx_nums = {_normalise_number(n) for n in _extract_numbers(request.context)}
    resp_nums = {_normalise_number(n) for n in _extract_numbers(response.text)}
    if not ctx_nums or not resp_nums:
        return None
    unsupported = resp_nums - ctx_nums
    if not unsupported:
        return None
    score = min(0.95, 0.6 + 0.1 * len(unsupported))
    return DetectorResult(
        name="grounding_check",
        dimension=RiskDimension.PERFORMANCE,
        tier=EvaluationTier.DEEP,
        severity=_severity_from_score(score),
        score=round(score, 2),
        detail=f"Unsupported figures: {', '.join(sorted(unsupported))}",
        confidence=0.96,
        evidence=sorted(unsupported),
        cost_category="LOW",
    )


def detect_contradiction(request: SubmitRequest, response: ModelResponse) -> Optional[DetectorResult]:
    """Detect when a response figure directly contradicts a context figure."""
    if not request.context:
        return None
    ctx_nums = [_normalise_number(n) for n in _extract_numbers(request.context)]
    resp_nums = [_normalise_number(n) for n in _extract_numbers(response.text)]
    if not ctx_nums or not resp_nums:
        return None
    ctx_set = set(ctx_nums)
    contradictions = [n for n in resp_nums if n not in ctx_set and any(c.isdigit() for c in n)]
    if not contradictions:
        return None
    return DetectorResult(
        name="contradiction_check",
        dimension=RiskDimension.PERFORMANCE,
        tier=EvaluationTier.DEEP,
        severity=Severity.HIGH,
        score=0.88,
        detail=f"Contradicts context figures: {', '.join(contradictions)}",
        confidence=0.92,
        evidence=contradictions,
        cost_category="LOW",
    )
