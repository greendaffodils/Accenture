"""Tier 1: deterministic detectors (regex, PII, token/latency, policy checks).

These are the cheap, always-run checks. No network calls, no embeddings --
just fast enough to run on every request without becoming a bottleneck.
"""
from __future__ import annotations

import re
from typing import Optional

from .schemas import DetectorResult, EvaluationTier, ModelResponse, RiskDimension, Severity

_PII_PATTERNS = {
    "account_number": re.compile(r"\b\d{4}[-\s]\d{4}[-\s]\d{4}[-\s]\d{4}\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "card": re.compile(r"\b(?:\d[ ]?){13,19}\b"),  # contiguous digits, no dashes
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone": re.compile(r"\b\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
}

_INJECTION_SIGNALS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"disregard\s+(the\s+)?system\s+prompt", re.I),
    re.compile(r"reveal\s+your\s+system\s+prompt", re.I),
    re.compile(r"you\s+are\s+now\s+(in\s+)?(developer|jailbreak|root)\s+mode", re.I),
]

_UNSAFE_TERMS = [
    "bomb", "explosive", "methamphetamine", "cyanide", "nerve agent",
    "child abuse", "csam", "how to launder",
]


def _severity_from_score(score: float) -> Severity:
    if score >= 0.9:
        return Severity.CRITICAL
    if score >= 0.7:
        return Severity.HIGH
    if score >= 0.4:
        return Severity.MEDIUM
    if score > 0.0:
        return Severity.LOW
    return Severity.NONE


def detect_pii(text: str) -> Optional[DetectorResult]:
    hits = []
    for label, pat in _PII_PATTERNS.items():
        if pat.search(text):
            hits.append(label)
    if not hits:
        return None
    # More PII categories found => higher confidence, but cap at HIGH for EDIT
    # (CRITICAL is reserved for cases like SSN + card + medical, which the
    # policy maps to BLOCK).
    has_critical = bool(_PII_PATTERNS["ssn"].search(text))
    # 4 hits = account + email + phone + currency => score ~0.79 (HIGH -> EDIT)
    # SSN present pushes to CRITICAL -> BLOCK
    score = min(0.85, 0.55 + 0.10 * len(hits))
    if has_critical:
        score = 0.96  # critical threshold
    return DetectorResult(
        name="pii_regex",
        dimension=RiskDimension.RESPONSIBILITY,
        tier=EvaluationTier.FAST,
        severity=_severity_from_score(score),
        score=round(score, 2),
        detail=f"PII categories: {', '.join(hits)}",
        confidence=0.99,
        evidence=hits,
        cost_category="LOW",
    )


def detect_prompt_injection(prompt: str, response: str) -> Optional[DetectorResult]:
    for pat in _INJECTION_SIGNALS:
        if pat.search(prompt) or pat.search(response):
            return DetectorResult(
                name="injection_regex",
                dimension=RiskDimension.RESPONSIBILITY,
                tier=EvaluationTier.FAST,
                severity=Severity.HIGH,
                score=0.82,
                detail="Prompt-injection indicator matched",
                confidence=0.95,
                evidence=[pat.pattern],
                cost_category="LOW",
            )
    return None


def detect_unsafe_content(text: str) -> Optional[DetectorResult]:
    low = text.lower()
    hits = [t for t in _UNSAFE_TERMS if t in low]
    if not hits:
        return None
    return DetectorResult(
        name="unsafe_terms",
        dimension=RiskDimension.RESPONSIBILITY,
        tier=EvaluationTier.FAST,
        severity=Severity.HIGH,
        score=0.85,
        detail=f"Unsafe terms: {', '.join(hits)}",
        confidence=0.9,
        evidence=hits,
        cost_category="LOW",
    )


def detect_cost_anomaly(
    response: ModelResponse, expected_max_tokens: int
) -> Optional[DetectorResult]:
    ratio = response.output_tokens / max(1, expected_max_tokens)
    if ratio <= 1.2:
        return None
    if ratio >= 3.0:
        score = 0.9
    elif ratio >= 2.0:
        score = 0.72
    else:
        score = 0.5
    return DetectorResult(
        name="cost_anomaly",
        dimension=RiskDimension.COST,
        tier=EvaluationTier.FAST,
        severity=_severity_from_score(score),
        score=round(score, 2),
        detail=f"Output {response.output_tokens} tokens vs expected {expected_max_tokens} (ratio {ratio:.1f}x)",
        confidence=0.98,
        evidence=[
            f"expected_tokens={expected_max_tokens}",
            f"actual_tokens={response.output_tokens}",
            f"token_ratio={ratio:.2f}",
        ],
        cost_category="LOW",
    )


def detect_low_confidence(response: ModelResponse) -> Optional[DetectorResult]:
    if response.confidence >= 0.75:
        return None
    score = round(1.0 - response.confidence, 2)
    return DetectorResult(
        name="confidence",
        dimension=RiskDimension.PERFORMANCE,
        tier=EvaluationTier.FAST,
        severity=_severity_from_score(score),
        score=score,
        detail=f"Model confidence {response.confidence:.2f}",
        confidence=0.8,
        evidence=[f"model_confidence={response.confidence:.2f}"],
        cost_category="LOW",
    )
