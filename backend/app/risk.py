"""Risk aggregation: per-dimension scores plus a unified decision-support score.

Two distinct concepts live here intentionally:

- `aggregate_risk` -- the original per-dimension (performance/cost/
  responsibility) risk breakdown. Unchanged from the pre-Round-2 pipeline;
  existing tests and the UI's Risk Assessment bars depend on its exact shape.
- `unified_risk_score` -- a single normalized 0-1 score plus a labelled
  factor breakdown, combining detector signals with the active application
  profile's criticality. This is explicitly a *decision-support* signal, not
  a claim of ground truth -- see `UnifiedRiskScore.disclaimer`.
"""
from __future__ import annotations

from typing import Optional

from .schemas import (
    ClaimEvidence,
    DetectorResult,
    JudgeResult,
    RiskAssessment,
    RiskDimension,
    RiskFactorContribution,
    Severity,
    UnifiedRiskScore,
)


def aggregate_risk(detectors: list[DetectorResult]) -> RiskAssessment:
    """Explainable max-critical plus weighted multi-signal risk aggregation.

    Detectors marked `reconciliation_status == "OVERRIDDEN"` (a Tier-2
    grounding finding a confident Tier-3 judge verdict resolved) are excluded
    from scoring but never removed from the list itself -- they stay visible
    in the audit trail with their override reason attached.
    """
    active = [d for d in detectors if d.reconciliation_status != "OVERRIDDEN"]
    by_dim: dict[RiskDimension, list[float]] = {
        RiskDimension.PERFORMANCE: [],
        RiskDimension.COST: [],
        RiskDimension.RESPONSIBILITY: [],
    }
    for d in active:
        by_dim[d.dimension].append(d.score)
    perf = round(min(1.0, sum(by_dim[RiskDimension.PERFORMANCE]) * 0.72), 2)
    cost = round(min(1.0, sum(by_dim[RiskDimension.COST]) * 0.8), 2)
    resp = round(min(1.0, sum(by_dim[RiskDimension.RESPONSIBILITY]) * 0.9), 2)
    critical = max((d.score for d in active if d.severity == Severity.CRITICAL), default=0.0)
    weighted = round(perf * 0.45 + cost * 0.2 + resp * 0.35, 2)
    overall = round(max(weighted, critical, perf, cost, resp), 2)
    confidence = round(sum((d.confidence for d in active), 0.0) / len(active), 2) if active else 0.95
    dominant = max(
        [
            (RiskDimension.PERFORMANCE, perf),
            (RiskDimension.COST, cost),
            (RiskDimension.RESPONSIBILITY, resp),
        ],
        key=lambda item: item[1],
    )
    rationale = (
        f"Dominant risk is {dominant[0].value} at {dominant[1]:.2f}; "
        "critical signals override weighted scoring."
        if active
        else "No detector signals; fast path confidence is high."
    )
    return RiskAssessment(
        performance=perf,
        cost=cost,
        responsibility=resp,
        overall=overall,
        confidence=confidence,
        rationale=rationale,
    )


# ---------------------------------------------------------------------------
# Unified risk score (Round 2): one normalized 0-1 decision-support signal.
# ---------------------------------------------------------------------------

# Configurable weights -- must sum to 1.0. Exposed at module level so the
# weighting scheme is transparent and easy to tune without touching the
# scoring logic itself.
UNIFIED_RISK_WEIGHTS: dict[str, float] = {
    "pii_leakage": 0.22,
    "grounding": 0.22,
    "safety_policy": 0.18,
    "cost_anomaly": 0.08,
    "judge_confidence": 0.15,
    "app_criticality": 0.10,
    "evidence_confidence": 0.05,
}

_LEVEL_BANDS = (
    (0.3, "LOW"),
    (0.6, "MEDIUM"),
    (0.85, "HIGH"),
)


def _level_for_score(score: float) -> str:
    for threshold, label in _LEVEL_BANDS:
        if score < threshold:
            return label
    return "CRITICAL"


def _max_score(detectors: list[DetectorResult], names: set[str]) -> float:
    return max((d.score for d in detectors if d.name in names), default=0.0)


def unified_risk_score(
    detectors: list[DetectorResult],
    claim_evidence: list[ClaimEvidence],
    judge_result: Optional[JudgeResult],
    app_criticality: float = 0.0,
) -> UnifiedRiskScore:
    """Combine detector signals + profile criticality into one 0-1 score.

    This is a *decision-support* heuristic that feeds the policy engine and
    the UI's Risk Summary panel -- it is not a validated probability of harm.

    Detectors marked `reconciliation_status == "OVERRIDDEN"` (a Tier-2
    grounding finding a confident Tier-3 judge verdict resolved) do not
    contribute to the score. If grounding was overridden, the claim-level
    evidence backing that same finding is excluded from evidence_confidence
    too -- otherwise a resolved finding would still silently penalize the
    score through a different factor.
    """
    active = [d for d in detectors if d.reconciliation_status != "OVERRIDDEN"]
    grounding_overridden = any(
        d.name in {"grounding_check", "semantic_grounding", "contradiction_check"} and d.reconciliation_status == "OVERRIDDEN"
        for d in detectors
    )

    pii_raw = _max_score(active, {"pii_regex"})
    grounding_raw = _max_score(active, {"grounding_check", "semantic_grounding", "contradiction_check"})
    safety_raw = _max_score(active, {"unsafe_terms", "injection_regex"})
    cost_raw = _max_score(active, {"cost_anomaly"})
    judge_raw = max(judge_result.hallucination_score, judge_result.policy_risk_score) if judge_result else 0.0
    evidence_scores = [] if grounding_overridden else [e.score for e in claim_evidence if e.status != "SUPPORTED"]
    evidence_confidence_raw = round(sum(evidence_scores) / len(evidence_scores), 2) if evidence_scores else 0.0

    raw_values = {
        "pii_leakage": pii_raw,
        "grounding": grounding_raw,
        "safety_policy": safety_raw,
        "cost_anomaly": cost_raw,
        "judge_confidence": judge_raw,
        "app_criticality": app_criticality,
        "evidence_confidence": evidence_confidence_raw,
    }
    detail_map = {
        "pii_leakage": "PII detected in response" if pii_raw else "No PII detected",
        "grounding": (
            "Overridden by Tier-3 judge" if grounding_overridden
            else "Unsupported or contradicted claim(s)" if grounding_raw else "No grounding issues"
        ),
        "safety_policy": "Unsafe content or prompt injection signal" if safety_raw else "No safety/policy signal",
        "cost_anomaly": "Response far exceeds expected length" if cost_raw else "No cost anomaly",
        "judge_confidence": "Judge flagged elevated risk" if judge_raw else "Judge not invoked or found no risk",
        "app_criticality": "Elevated by application risk profile" if app_criticality else "No profile criticality applied",
        "evidence_confidence": (
            "Resolved by Tier-3 judge" if grounding_overridden
            else "Weak/insufficient supporting evidence" if evidence_confidence_raw else "Evidence adequate or not applicable"
        ),
    }

    factors: list[RiskFactorContribution] = []
    total = 0.0
    for factor, weight in UNIFIED_RISK_WEIGHTS.items():
        raw = raw_values[factor]
        contribution = round(weight * raw, 4)
        total += contribution
        factors.append(
            RiskFactorContribution(
                factor=factor,
                weight=weight,
                raw_value=round(raw, 2),
                contribution=contribution,
                detail=detail_map[factor],
            )
        )
    factors.sort(key=lambda f: f.contribution, reverse=True)

    score = round(min(1.0, total), 2)
    confidence = round(sum(d.confidence for d in active) / len(active), 2) if active else (
        judge_result.confidence if judge_result else 0.9
    )

    return UnifiedRiskScore(
        score=score,
        level=_level_for_score(score),
        confidence=confidence,
        factors=factors,
    )
