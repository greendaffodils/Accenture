"""Core ControlPlane pipeline:

request -> model -> evaluate -> risk -> conversation inheritance ->
unified risk -> policy -> intervention -> audit -> (human review).

Round 2 additions are all additive: an optional application profile shapes
policy strictness and judge triggering, a lightweight conversation store lets
risk from an earlier turn propagate into a later one, and every decision now
carries a numbered explanation. None of this changes behavior when a request
carries no `application_profile`/`conversation_id` -- see policy_engine's
monotonic override guarantee.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from .audit import audit_logger
from .conversation import TurnRecord, conversation_store
from .evaluator import evaluate
from .intervention import apply_intervention
from .model_adapter import ModelAdapter, ModelGenerationError, get_model_adapter
from .policy_engine import apply_policy_overrides, build_decision_explanation, decide, default_decision
from .profiles import PROFILE_TABLE, profile_criticality
from .review_queue import review_queue
from .risk import aggregate_risk, unified_risk_score
from .schemas import (
    Action,
    AuditEvent,
    CostAnalysis,
    DetectorResult,
    EvaluationTier,
    InterventionResult,
    IssueType,
    ModelResponse,
    PipelineResult,
    PolicyDecision,
    ReviewItem,
    RiskDimension,
    Severity,
    SubmitRequest,
)

# Rough cost model (USD per 1K tokens) -- clearly a simulation for the prototype.
_COST_PER_1K = 0.002

# Inherited-risk severity -> representative detector score (consistent with
# _severity_from_score's own bands: >=0.7 HIGH, >=0.4 MEDIUM).
_INHERITED_SCORE = {
    Severity.HIGH: 0.75,
    Severity.MEDIUM: 0.5,
}


def _estimate_cost_usd(input_tokens: int, output_tokens: int) -> float:
    return round((input_tokens + output_tokens) / 1000 * _COST_PER_1K, 6)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cost_analysis(
    expected_tokens: int, actual_tokens: int, estimated_cost: float, judge_result=None
) -> CostAnalysis:
    ratio = round(actual_tokens / max(1, expected_tokens), 2)
    efficiency = round(max(0.0, min(1.0, expected_tokens / max(1, actual_tokens))), 2)
    opportunity = None
    if ratio > 1.2:
        opportunity = "OPTIMIZE: response-level cost optimization; inference cost was already incurred."
    # Evaluation cost reflects only a real (non-simulated) Tier 3 judge call
    # with reported token usage -- never fabricated for simulated/no-judge cases.
    eval_tokens = 0
    eval_cost = 0.0
    if judge_result is not None and judge_result.mode == "REAL" and judge_result.input_tokens is not None:
        eval_tokens = judge_result.input_tokens + (judge_result.output_tokens or 0)
        eval_cost = _estimate_cost_usd(judge_result.input_tokens, judge_result.output_tokens or 0)
    return CostAnalysis(
        expected_tokens=expected_tokens,
        actual_tokens=actual_tokens,
        token_ratio=ratio,
        estimated_cost_usd=estimated_cost,
        cost_efficiency_score=efficiency,
        intervention_opportunity=opportunity,
        evaluation_cost_usd=eval_cost,
        evaluation_tokens=eval_tokens,
    )


def _dominant_dimension(risk) -> RiskDimension:
    scores = {
        RiskDimension.PERFORMANCE: risk.performance,
        RiskDimension.COST: risk.cost,
        RiskDimension.RESPONSIBILITY: risk.responsibility,
    }
    return max(scores, key=scores.get)


def _inherited_risk_detector(severity: Severity, prior_level: str) -> DetectorResult:
    score = _INHERITED_SCORE[severity]
    return DetectorResult(
        name="inherited_risk",
        dimension=RiskDimension.RESPONSIBILITY,
        tier=EvaluationTier.FAST,
        severity=severity,
        score=score,
        detail=f"Inherited risk from an earlier turn in this conversation (that turn's risk level: {prior_level})",
        confidence=0.8,
        evidence=[f"prior_turn_risk_level={prior_level}"],
        cost_category="LOW",
    )


def _failure_result(
    request: SubmitRequest,
    request_id: str,
    timestamp: str,
    model_name: str,
    reason: str,
    profile,
    t0: float,
) -> PipelineResult:
    """Build a graceful result when model generation itself fails. No
    evaluation is possible without a response, so the fail-safe policy
    applies directly -- this must never silently resolve to ALLOW."""
    placeholder = ModelResponse(
        text="[No response generated -- model call failed]",
        model_name=model_name,
        input_tokens=0,
        output_tokens=0,
        latency_ms=0,
        confidence=0.0,
    )
    fail_safe_action = profile.fail_safe_action if profile is not None else Action.ESCALATE
    policy = PolicyDecision(
        policy_id="FAILSAFE_V1",
        issue=IssueType.EVALUATION_FAILURE,
        severity=Severity.CRITICAL,
        action=fail_safe_action,
        rationale=f"Model generation failed ({reason}); fail-safe action applied",
    )
    reviewer_required = fail_safe_action == Action.ESCALATE
    final_response = (
        f"[ControlPlane could not generate or evaluate a response: {reason}. "
        f"Fail-safe action: {fail_safe_action.value}.]"
    )
    intervention = InterventionResult(
        action=fail_safe_action,
        original_response=placeholder.text,
        final_response=final_response,
        edits_applied=["Fail-safe policy applied due to evaluation failure"],
        reviewer_required=reviewer_required,
    )
    decision_explanation = [
        "1. Model generation or evaluation failed before a response could be assessed.",
        f"2. Fail-safe policy applied: {policy.rationale}",
    ]
    eval_latency_ms = int((time.perf_counter() - t0) * 1000)

    audit_event = AuditEvent(
        request_id=request_id,
        timestamp=timestamp,
        application=request.application,
        model=model_name,
        prompt=request.prompt,
        original_response=placeholder.text,
        final_response=intervention.final_response,
        risk=aggregate_risk([]),
        issues=[IssueType.EVALUATION_FAILURE],
        detectors=[],
        evaluation_steps=[],
        policy=policy,
        action=fail_safe_action,
        evaluation_latency_ms=eval_latency_ms,
        estimated_cost_usd=0.0,
        evaluation_path=[],
        detectors_invoked=[],
        detectors_skipped=[],
        evaluation_tier_reached=EvaluationTier.FAST,
        judge_invoked=False,
        judge_model=None,
        judge_result=None,
        semantic_grounding_score=None,
        claim_evidence=[],
        policy_selected=policy.policy_id,
        intervention=intervention.final_response,
        evaluation_mode="SIMULATED",
        cost_analysis=None,
        application_profile=profile.id if profile else None,
        unified_risk=None,
        decision_explanation=decision_explanation,
        evaluation_failure=reason,
        conversation_id=request.conversation_id,
        turn_index=request.turn_index,
    )
    audit_logger.record(audit_event)

    if fail_safe_action == Action.ESCALATE:
        review_queue.enqueue(
            ReviewItem(
                request_id=request_id,
                timestamp=timestamp,
                application=request.application,
                prompt=request.prompt,
                original_response=placeholder.text,
                model_response=placeholder.text,
                risk_reason=policy.rationale,
                confidence=0.0,
                recommended_action=fail_safe_action,
                risk=audit_event.risk,
                issues=[IssueType.EVALUATION_FAILURE],
                policy=policy,
                dominant_risk_dimension=RiskDimension.RESPONSIBILITY,
                detected_issues=[],
                evidence=[],
                judge_rationale=None,
                recommended_action_text=policy.rationale,
                application_profile=profile.id if profile else None,
                decision_explanation=decision_explanation,
            )
        )

    return PipelineResult(
        request_id=request_id,
        application=request.application,
        timestamp=timestamp,
        prompt=request.prompt,
        context=request.context,
        model_response=placeholder,
        detectors=[],
        evaluation_steps=[],
        risk=audit_event.risk,
        issues=[IssueType.EVALUATION_FAILURE],
        policy=policy,
        intervention=intervention,
        audit_event_id=request_id,
        evaluation_latency_ms=eval_latency_ms,
        estimated_cost_usd=0.0,
        status=fail_safe_action,
        evaluation_path=[],
        detectors_invoked=[],
        detectors_skipped=[],
        evaluation_tier_reached=EvaluationTier.FAST,
        judge_invoked=False,
        judge_model=None,
        judge_result=None,
        semantic_grounding_score=None,
        claim_evidence=[],
        evaluation_mode="SIMULATED",
        cost_analysis=None,
        application_profile=profile.id if profile else None,
        unified_risk=None,
        decision_explanation=decision_explanation,
        evaluation_failure=reason,
        conversation_id=request.conversation_id,
        turn_index=request.turn_index,
    )


def run_pipeline(
    request: SubmitRequest, adapter: ModelAdapter | None = None
) -> PipelineResult:
    """Execute the full ControlPlane pipeline for a single request."""
    request_id = f"req_{uuid.uuid4().hex[:12]}"
    timestamp = _now_iso()
    t0 = time.perf_counter()

    model = adapter or get_model_adapter()
    profile = PROFILE_TABLE.get(request.application_profile) if request.application_profile else None

    try:
        model_response = model.generate(request)
    except ModelGenerationError as exc:
        return _failure_result(request, request_id, timestamp, getattr(model, "name", "unknown"), str(exc), profile, t0)
    except Exception as exc:  # noqa: BLE001 -- any unexpected adapter failure is still a failure, not a silent ALLOW
        return _failure_result(request, request_id, timestamp, getattr(model, "name", "unknown"), str(exc), profile, t0)

    detectors, steps, issues, eval_meta = evaluate(request, model_response, profile)

    # Multi-turn risk propagation: check for a risky prior turn in the same
    # conversation before finalizing risk/policy for this turn.
    prior = conversation_store.prior_signal(request.conversation_id)
    inherited_risk_from: str | None = None
    if prior is not None:
        severity = prior.inherited_severity()
        if severity is not None:
            detectors = detectors + [_inherited_risk_detector(severity, prior.risk_level)]
            if IssueType.INHERITED_RISK not in issues:
                issues = issues + [IssueType.INHERITED_RISK]
            inherited_risk_from = prior.request_id

    risk = aggregate_risk(detectors)
    risk_score = unified_risk_score(detectors, eval_meta["claim_evidence"], eval_meta["judge_result"], profile_criticality(profile))

    # Record this turn's own (pre-decision) signal for any future turn in the
    # same conversation to read -- intrinsic risk, not further amplified by
    # whatever this turn itself inherited.
    if request.conversation_id:
        conversation_store.record_turn(
            TurnRecord(
                conversation_id=request.conversation_id,
                turn_index=request.turn_index,
                request_id=request_id,
                risk_level=risk_score.level,
                grounding_statuses=[e.status for e in eval_meta["claim_evidence"]],
            )
        )

    baseline_policy = decide(issues, detectors) or default_decision()
    policy = apply_policy_overrides(baseline_policy, profile, risk_score, eval_meta["evaluation_failure"])
    action = policy.action

    intervention = apply_intervention(action, request, model_response, policy, issues)
    decision_explanation = build_decision_explanation(
        policy, profile, risk_score, eval_meta["judge_result"], inherited_risk_from
    )

    eval_latency_ms = int((time.perf_counter() - t0) * 1000)
    est_cost = _estimate_cost_usd(model_response.input_tokens, model_response.output_tokens)
    cost_analysis = _cost_analysis(
        request.expected_max_tokens, model_response.output_tokens, est_cost, eval_meta["judge_result"]
    )

    audit_event = AuditEvent(
        request_id=request_id,
        timestamp=timestamp,
        application=request.application,
        model=model_response.model_name,
        prompt=request.prompt,
        original_response=model_response.text,
        final_response=intervention.final_response,
        risk=risk,
        issues=issues,
        detectors=detectors,
        evaluation_steps=steps,
        policy=policy if policy.policy_id != "DEFAULT_ALLOW" else None,
        action=action,
        evaluation_latency_ms=eval_latency_ms,
        estimated_cost_usd=est_cost,
        evaluation_path=eval_meta["evaluation_path"],
        detectors_invoked=eval_meta["detectors_invoked"],
        detectors_skipped=eval_meta["detectors_skipped"],
        evaluation_tier_reached=eval_meta["evaluation_tier_reached"],
        judge_invoked=eval_meta["judge_invoked"],
        judge_model=eval_meta["judge_model"],
        judge_result=eval_meta["judge_result"],
        semantic_grounding_score=eval_meta["semantic_grounding_score"],
        claim_evidence=eval_meta["claim_evidence"],
        policy_selected=policy.policy_id,
        intervention=", ".join(intervention.edits_applied) if intervention.edits_applied else intervention.final_response,
        evaluation_mode=eval_meta["evaluation_mode"],
        cost_analysis=cost_analysis,
        application_profile=profile.id if profile else None,
        unified_risk=risk_score,
        decision_explanation=decision_explanation,
        evaluation_failure=eval_meta["evaluation_failure"],
        conversation_id=request.conversation_id,
        turn_index=request.turn_index,
        inherited_risk_from=inherited_risk_from,
    )
    audit_logger.record(audit_event)

    if action == Action.ESCALATE:
        review_queue.enqueue(
            ReviewItem(
                request_id=request_id,
                timestamp=timestamp,
                application=request.application,
                prompt=request.prompt,
                original_response=model_response.text,
                model_response=model_response.text,
                risk_reason=policy.rationale,
                confidence=risk.overall,
                recommended_action=action,
                risk=risk,
                issues=issues,
                policy=policy,
                dominant_risk_dimension=_dominant_dimension(risk),
                detected_issues=detectors,
                evidence=eval_meta["claim_evidence"],
                judge_rationale=eval_meta["judge_result"].rationale if eval_meta["judge_result"] else None,
                recommended_action_text=policy.rationale,
                application_profile=profile.id if profile else None,
                unified_risk=risk_score,
                decision_explanation=decision_explanation,
            )
        )

    return PipelineResult(
        request_id=request_id,
        application=request.application,
        timestamp=timestamp,
        prompt=request.prompt,
        context=request.context,
        model_response=model_response,
        detectors=detectors,
        evaluation_steps=steps,
        risk=risk,
        issues=issues,
        policy=policy if policy.policy_id != "DEFAULT_ALLOW" else None,
        intervention=intervention,
        audit_event_id=request_id,
        evaluation_latency_ms=eval_latency_ms,
        estimated_cost_usd=est_cost,
        status=action,
        evaluation_path=eval_meta["evaluation_path"],
        detectors_invoked=eval_meta["detectors_invoked"],
        detectors_skipped=eval_meta["detectors_skipped"],
        evaluation_tier_reached=eval_meta["evaluation_tier_reached"],
        judge_invoked=eval_meta["judge_invoked"],
        judge_model=eval_meta["judge_model"],
        judge_result=eval_meta["judge_result"],
        semantic_grounding_score=eval_meta["semantic_grounding_score"],
        claim_evidence=eval_meta["claim_evidence"],
        evaluation_mode=eval_meta["evaluation_mode"],
        cost_analysis=cost_analysis,
        application_profile=profile.id if profile else None,
        unified_risk=risk_score,
        decision_explanation=decision_explanation,
        evaluation_failure=eval_meta["evaluation_failure"],
        conversation_id=request.conversation_id,
        turn_index=request.turn_index,
        inherited_risk_from=inherited_risk_from,
    )
