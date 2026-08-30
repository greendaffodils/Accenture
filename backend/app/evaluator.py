"""Tiered response evaluator -- orchestration only.

Tier 1 = deterministic rules (detectors.py).
Tier 2 = semantic grounding / contradiction comparison (grounding.py).
Tier 3 = LLM judge -- real when configured, otherwise a clearly-labelled
simulation (judge.py). Invoked only for cases that justify the cost.

The evaluator is *adaptive*: if Tier 1 produces only low-risk signals we stop
early and never invoke deeper tiers. This is the core "ControlPlane must not
become an expensive bottleneck" principle. Round 2 adds a further trigger:
an application profile can force independent verification (Tier 3) even on
an otherwise-clean response, when the business context demands it.
"""
from __future__ import annotations

from typing import Optional

from .detectors import (
    detect_cost_anomaly,
    detect_low_confidence,
    detect_pii,
    detect_prompt_injection,
    detect_unsafe_content,
)
from .grounding import _claim_sentences, _extract_numbers, detect_contradiction, detect_grounding, semantic_grounding
from .judge import judge_clears_finding, judge_override_confidence_threshold, run_judge
from .schemas import (
    ClaimEvidence,
    DetectorResult,
    EvaluationStep,
    EvaluationTier,
    IssueType,
    JudgeResult,
    ModelResponse,
    ProfileConfig,
    Severity,
    SubmitRequest,
)


def _judge_detector(judge: JudgeResult) -> DetectorResult:
    from .schemas import RiskDimension
    from .detectors import _severity_from_score

    score = max(judge.hallucination_score, judge.policy_risk_score)
    return DetectorResult(
        name="llm_judge" if judge.mode == "REAL" else "llm_judge_simulated",
        dimension=RiskDimension.PERFORMANCE,
        tier=EvaluationTier.JUDGE,
        severity=_severity_from_score(score),
        score=round(score, 2),
        detail=judge.rationale,
        confidence=judge.confidence,
        evidence=[judge.recommended_action or ""],
        cost_category="HIGH",
    )


# Tier-2 detectors eligible for Tier-3 reconciliation. Deliberately narrow:
# PII, safety, injection, and cost detectors are never in this set, so they
# can never be overridden by a judge verdict, regardless of how confident or
# clean that verdict is (a hard requirement, not a tuning knob).
_GROUNDING_DETECTOR_NAMES = {"grounding_check", "semantic_grounding", "contradiction_check"}
_GROUNDING_ISSUES = {IssueType.CONTRADICTION, IssueType.LOW_GROUNDING}


def _reconcile_tier2_with_judge(
    detectors: list[DetectorResult],
    issues: list[IssueType],
    judge_result: JudgeResult,
) -> tuple[list[DetectorResult], list[IssueType], bool]:
    """Let a confident, clean Tier-3 verdict resolve a Tier-2 grounding/
    contradiction finding before the policy engine ever sees it.

    Tier 2 is a screening mechanism -- cheap regex/embedding heuristics that
    can mismatch the wrong chunk of context. It should not permanently
    determine the final decision once Tier 3 has been explicitly invoked to
    resolve that exact uncertainty. This function never touches PII, safety,
    injection, or cost detectors, and it only ever *removes* a grounding-
    family issue -- it can't add risk or invent a new one.

    Returns (reconciled_detectors, reconciled_issues, any_overridden).
    """
    eligible = [d for d in detectors if d.name in _GROUNDING_DETECTOR_NAMES]
    if not eligible:
        return detectors, issues, False

    threshold = judge_override_confidence_threshold()
    clean = judge_clears_finding(judge_result)
    judge_confident = judge_result.confidence >= threshold

    reconciled: list[DetectorResult] = []
    for d in detectors:
        if d.name not in _GROUNDING_DETECTOR_NAMES:
            reconciled.append(d)
            continue
        if clean:
            reconciled.append(
                d.model_copy(
                    update={
                        "reconciliation_status": "OVERRIDDEN",
                        "override_reason": (
                            f"Tier-3 judge ({judge_result.mode.lower()}) cleared this finding with "
                            f"confidence {judge_result.confidence:.2f} (grounded_score="
                            f"{judge_result.grounded_score:.2f}, hallucination_score="
                            f"{judge_result.hallucination_score:.2f}): {judge_result.rationale}"
                        ),
                    }
                )
            )
        elif judge_confident:
            reconciled.append(d.model_copy(update={"reconciliation_status": "CONFIRMED"}))
        else:
            reconciled.append(d.model_copy(update={"reconciliation_status": "UNCERTAIN"}))

    if clean:
        issues = [i for i in issues if i not in _GROUNDING_ISSUES]
        return reconciled, issues, True

    # Not clean (confirmed or uncertain): retain the Tier-2 issue exactly as
    # before -- this is the existing fail-safe behavior for an unconvincing
    # or unavailable/simulated judge verdict.
    return reconciled, issues, False


def _has_factual_claims(text: str) -> bool:
    return bool(_claim_sentences(text))


def _safe_call(name: str, fn, *args):
    """Run a detector/grounding function, catching any crash so one bad
    check can't take down the whole pipeline. Returns (result, failure)."""
    try:
        return fn(*args), None
    except Exception as exc:  # noqa: BLE001
        return None, f"{name}: {exc}"


def _should_invoke_judge(
    request: SubmitRequest,
    response: ModelResponse,
    detectors: list[DetectorResult],
    claim_evidence: list[ClaimEvidence],
    profile: Optional[ProfileConfig] = None,
) -> tuple[bool, str]:
    from .schemas import RiskDimension

    performance = [d for d in detectors if d.dimension == RiskDimension.PERFORMANCE]
    medium_perf = [d for d in performance if d.severity == Severity.MEDIUM]
    medium_all = [d for d in detectors if d.severity == Severity.MEDIUM]
    has_weak_grounding = any(
        e.status in {"INSUFFICIENT_EVIDENCE", "CONTRADICTED"} and e.score < 0.7
        for e in claim_evidence
    )
    high_consequence = any(
        word in f"{request.prompt} {request.context or ''}".lower()
        for word in ("revenue", "finance", "medical", "legal", "account", "customer", "security")
    )
    if profile is not None and profile.always_invoke_judge:
        return True, f"Application profile '{profile.name}' requires independent verification for critical decisions"
    if performance and has_weak_grounding:
        return True, "Tier 2 found unsupported or contradictory claims with incomplete confidence"
    if len(medium_all) >= 2:
        return True, "Multiple medium-risk signals justify independent review"
    if high_consequence and performance:
        return True, "Potential consequence of a wrong answer is high"
    if request.context and _has_factual_claims(response.text) and not claim_evidence:
        return True, "Factual claims could not be grounded by lightweight checks"
    if medium_perf:
        return True, "Medium ambiguity in performance signals"
    return False, "No judge trigger met"


def evaluate(
    request: SubmitRequest, response: ModelResponse, profile: Optional[ProfileConfig] = None
) -> tuple[list[DetectorResult], list[EvaluationStep], list[IssueType], dict]:
    """Run tiered evaluation. Returns detectors, steps, issues, and path metadata.

    `profile` is optional and defaults to None, which preserves pre-Round-2
    behavior exactly -- it only adds the "always_invoke_judge" trigger and
    mentions the profile by name in the resulting reason string.
    """
    detectors: list[DetectorResult] = []
    steps: list[EvaluationStep] = []
    issues: list[IssueType] = []
    claim_evidence: list[ClaimEvidence] = []
    semantic_grounding_score: Optional[float] = None
    judge_result: Optional[JudgeResult] = None
    detectors_skipped: list[str] = []
    failures: list[str] = []

    # ---- Tier 1: fast checks ----------------------------------------------
    pii, f = _safe_call("pii_regex", detect_pii, response.text)
    failures += [f] if f else []
    injection, f = _safe_call("injection_regex", detect_prompt_injection, request.prompt, response.text)
    failures += [f] if f else []
    unsafe, f = _safe_call("unsafe_terms", detect_unsafe_content, response.text)
    failures += [f] if f else []
    cost, f = _safe_call("cost_anomaly", detect_cost_anomaly, response, request.expected_max_tokens)
    failures += [f] if f else []
    confidence, f = _safe_call("confidence", detect_low_confidence, response)
    failures += [f] if f else []

    fast_results = [pii, injection, unsafe, cost, confidence]
    fast_present = [d for d in fast_results if d is not None]
    detectors.extend(fast_present)

    def _issue_for(det: DetectorResult) -> Optional[IssueType]:
        return {
            "pii_regex": IssueType.PII,
            "injection_regex": IssueType.PROMPT_INJECTION,
            "unsafe_terms": IssueType.UNSAFE_CONTENT,
            "cost_anomaly": IssueType.COST_ANOMALY,
            "confidence": IssueType.LOW_CONFIDENCE,
        }.get(det.name)

    for d in fast_present:
        iss = _issue_for(d)
        if iss and iss not in issues:
            issues.append(iss)

    # Build fast-check step lines
    def _status(sev: Severity) -> str:
        return {Severity.NONE: "pass", Severity.LOW: "pass", Severity.MEDIUM: "warn",
                Severity.HIGH: "fail", Severity.CRITICAL: "fail"}.get(sev, "pass")

    step = EvaluationStep(
        tier=EvaluationTier.FAST,
        label="FAST CHECK",
        status="pass" if not fast_present else "warn",
        detail="; ".join(d.detail for d in fast_present) if fast_present else "No issues detected",
        cost_category="LOW",
    )
    # If any high/critical fast signal, mark fail
    if any(d.severity in (Severity.HIGH, Severity.CRITICAL) for d in fast_present):
        step.status = "fail"
    steps.append(step)

    # ---- Adaptive decision: do we need deep evaluation? -------------------
    high_risk_fast = any(d.severity in (Severity.HIGH, Severity.CRITICAL) for d in fast_present)
    medium_risk = any(d.severity == Severity.MEDIUM for d in fast_present)
    has_context = bool(request.context)

    # Deep if: meaningful risk, high-consequence context, or factual claims
    # whose grounding cannot be established by fast checks alone.
    has_response_figures = bool(_extract_numbers(response.text))
    has_factual_claims = _has_factual_claims(response.text)
    profile_forces_deep = profile is not None and profile.always_invoke_judge
    need_deep = (
        high_risk_fast
        or (medium_risk and has_context)
        or (has_context and has_response_figures)
        or (has_context and has_factual_claims and response.confidence < 0.95)
        or profile_forces_deep
    )

    if need_deep:
        deep_step = EvaluationStep(
            tier=EvaluationTier.DEEP,
            label="DEEP EVALUATION",
            status="warn",
            detail="Deeper checks engaged" if not profile_forces_deep else f"Deeper checks engaged (required by '{profile.name}' profile)",
            cost_category="MEDIUM",
        )
        grounding, f = _safe_call("grounding_check", detect_grounding, request, response)
        failures += [f] if f else []
        contradiction, f = _safe_call("contradiction_check", detect_contradiction, request, response)
        failures += [f] if f else []
        try:
            semantic, claim_evidence, semantic_grounding_score = semantic_grounding(request, response)
        except Exception as exc:  # noqa: BLE001
            semantic, claim_evidence, semantic_grounding_score = None, [], None
            failures.append(f"semantic_grounding: {exc}")
        deep_results = [d for d in (grounding, contradiction, semantic) if d is not None]
        detectors.extend(deep_results)
        for d in deep_results:
            if d.name in {"grounding_check", "semantic_grounding"} and IssueType.LOW_GROUNDING not in issues:
                issues.append(IssueType.LOW_GROUNDING)
            if d.name == "contradiction_check" and IssueType.CONTRADICTION not in issues:
                issues.append(IssueType.CONTRADICTION)
        if any(e.status == "CONTRADICTED" for e in claim_evidence) and IssueType.CONTRADICTION not in issues:
            issues.append(IssueType.CONTRADICTION)
        judge_needed, judge_reason = _should_invoke_judge(request, response, detectors, claim_evidence, profile)
        overrode_tier2 = False
        if judge_needed:
            judge_result = run_judge(request, response.text, detectors, claim_evidence, profile)
            judge = _judge_detector(judge_result)
            detectors.append(judge)
            # An INSUFFICIENT_EVIDENCE claim or a forced judge call that comes
            # back clean must not be mislabelled as a confirmed hallucination.
            if judge_result.hallucination_score >= 0.5 and IssueType.HALLUCINATION not in issues:
                issues.append(IssueType.HALLUCINATION)

            # --- Tier-2 <-> Tier-3 reconciliation ---------------------------
            # A confident, clean judge verdict can resolve (not just record)
            # a Tier-2 grounding/contradiction finding *before* the policy
            # engine runs. PII/safety/injection/cost detectors are never
            # eligible -- see _GROUNDING_DETECTOR_NAMES.
            detectors, issues, overrode_tier2 = _reconcile_tier2_with_judge(detectors, issues, judge_result)

            judge_step_detail = judge_reason
            if overrode_tier2:
                judge_step_detail = (
                    f"{judge_reason} -- Tier-2 grounding finding OVERRIDDEN "
                    f"(judge confidence {judge_result.confidence:.2f})"
                )
            steps.append(
                EvaluationStep(
                    tier=EvaluationTier.JUDGE,
                    label="LLM JUDGE" if judge_result.mode == "REAL" else "LLM JUDGE (SIMULATED)",
                    status="pass" if overrode_tier2 else ("warn" if judge.severity == Severity.MEDIUM else _status(judge.severity)),
                    detail=judge_step_detail,
                    cost_category="HIGH",
                )
            )
        else:
            detectors_skipped.append("llm_judge")
            steps.append(
                EvaluationStep(
                    tier=EvaluationTier.JUDGE,
                    label="LLM JUDGE",
                    status="pass",
                    detail="Judge not invoked",
                    invoked=False,
                    skipped_reason=judge_reason,
                    cost_category="HIGH",
                )
            )
        # Re-derive deep-tier status from the (possibly reconciled) detector
        # set -- an overridden Tier-2 finding should no longer read as a
        # failure once Tier 3 has resolved it.
        current_deep_results = [d for d in detectors if d.name in {"grounding_check", "semantic_grounding", "contradiction_check"}]
        active_deep_results = [d for d in current_deep_results if d.reconciliation_status != "OVERRIDDEN"]
        if overrode_tier2:
            deep_step.detail = "Deeper checks engaged; Tier-2 finding later overridden by Tier-3 judge"
            deep_step.status = "fail" if any(d.severity in (Severity.HIGH, Severity.CRITICAL) for d in active_deep_results) else "pass"
        elif any(d.severity in (Severity.HIGH, Severity.CRITICAL) for d in active_deep_results):
            deep_step.status = "fail"
        steps.append(deep_step)
    else:
        detectors_skipped.extend(["grounding_check", "semantic_grounding", "llm_judge"])
        steps.append(
            EvaluationStep(
                tier=EvaluationTier.FAST,
                label="EARLY EXIT",
                status="pass",
                detail="Deep evaluation avoided",
                invoked=False,
                skipped_reason="Low-risk fast checks had high confidence",
                cost_category="LOW",
            )
        )

    # Keep path display in pipeline order even when the deep step was appended
    # after a judge decision.
    order = {EvaluationTier.FAST: 0, EvaluationTier.DEEP: 1, EvaluationTier.JUDGE: 2}
    steps.sort(key=lambda s: order[s.tier])
    metadata = {
        "claim_evidence": claim_evidence,
        "semantic_grounding_score": semantic_grounding_score,
        "judge_result": judge_result,
        "judge_invoked": judge_result is not None,
        "judge_model": judge_result.model if judge_result else None,
        "evaluation_mode": judge_result.mode if judge_result else "SIMULATED",
        "detectors_invoked": [d.name for d in detectors],
        "detectors_skipped": detectors_skipped,
        "evaluation_path": [s.label for s in steps if s.invoked],
        "evaluation_tier_reached": EvaluationTier.JUDGE if judge_result else (EvaluationTier.DEEP if need_deep else EvaluationTier.FAST),
        "evaluation_failure": "; ".join(failures) if failures else None,
    }
    return detectors, steps, issues, metadata
