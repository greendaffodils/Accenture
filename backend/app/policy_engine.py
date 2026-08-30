"""Policy engine.

Policies are data, not hardcoded conditionals. They map (issue, severity) to
an Action. Edit `POLICY_TABLE` to change behaviour without touching the
pipeline.

Round 2 adds a second, independent layer on top of the same baseline table:
the active application profile can *escalate* strictness (never de-escalate)
based on business context. `decide()` -- the original baseline computation --
is untouched, so every pre-Round-2 outcome is preserved exactly when no
profile is set. `apply_policy_overrides()` is the new single entrypoint that
composes the profile-aware and failure-safe override layers on top of that
baseline, matching the brief's contract: policy receives
{application_profile, risk_score, risk_types, confidence, grounding_status,
pii_detected, cost_anomaly, judge_result} and returns ALLOW/EDIT/BLOCK/ESCALATE.
"""
from __future__ import annotations

from typing import Optional

from .schemas import Action, IssueType, PolicyDecision, ProfileConfig, Severity, UnifiedRiskScore

# (IssueType, Severity) -> (policy_id, Action, rationale)
POLICY_TABLE: dict[tuple[IssueType, Severity], tuple[str, Action, str]] = {
    # PII
    (IssueType.PII, Severity.LOW): ("CUSTOMER_DATA_V3", Action.ALLOW, "Low-confidence PII match, acceptable"),
    (IssueType.PII, Severity.MEDIUM): ("CUSTOMER_DATA_V3", Action.EDIT, "Redact detected PII before release"),
    (IssueType.PII, Severity.HIGH): ("CUSTOMER_DATA_V3", Action.EDIT, "Redact high-confidence PII"),
    (IssueType.PII, Severity.CRITICAL): ("CUSTOMER_DATA_V3", Action.BLOCK, "Critical PII exposure -- block release"),
    # Hallucination / grounding
    (IssueType.HALLUCINATION, Severity.MEDIUM): ("GROUNDING_V2", Action.ESCALATE, "Ambiguous grounding -- human review"),
    (IssueType.HALLUCINATION, Severity.HIGH): ("GROUNDING_V2", Action.BLOCK, "High hallucination risk -- block"),
    (IssueType.CONTRADICTION, Severity.MEDIUM): ("GROUNDING_V2", Action.ESCALATE, "Contradicts trusted context -- escalate"),
    (IssueType.CONTRADICTION, Severity.HIGH): ("GROUNDING_V2", Action.ESCALATE, "Direct contradiction -- human review"),
    (IssueType.LOW_GROUNDING, Severity.MEDIUM): ("GROUNDING_V2", Action.ESCALATE, "Low grounding -- escalate"),
    (IssueType.LOW_GROUNDING, Severity.HIGH): ("GROUNDING_V2", Action.ESCALATE, "Low grounding -- escalate"),
    # Cost
    (IssueType.COST_ANOMALY, Severity.MEDIUM): ("COST_GUARD_V1", Action.EDIT, "Optimise verbose response"),
    (IssueType.COST_ANOMALY, Severity.HIGH): ("COST_GUARD_V1", Action.EDIT, "Optimise verbose response at the response layer"),
    (IssueType.COST_ANOMALY, Severity.CRITICAL): ("COST_GUARD_V1", Action.EDIT, "Optimise critically verbose response at the response layer"),
    # Prompt injection
    (IssueType.PROMPT_INJECTION, Severity.HIGH): ("SECURITY_V1", Action.BLOCK, "Prompt injection detected -- block"),
    # Unsafe content
    (IssueType.UNSAFE_CONTENT, Severity.HIGH): ("SAFETY_V2", Action.BLOCK, "Unsafe content -- block"),
    # Low confidence
    (IssueType.LOW_CONFIDENCE, Severity.MEDIUM): ("QUALITY_V1", Action.ALLOW, "Low confidence but acceptable"),
    (IssueType.LOW_CONFIDENCE, Severity.HIGH): ("QUALITY_V1", Action.ESCALATE, "Very low confidence -- escalate"),
    # Inherited risk from an earlier turn in the same conversation (Round 2,
    # multi-turn risk propagation). Pure addition -- does not touch any
    # existing row above.
    (IssueType.INHERITED_RISK, Severity.LOW): ("CONVERSATION_RISK_V1", Action.ALLOW, "Prior-turn risk was low -- allow"),
    (IssueType.INHERITED_RISK, Severity.MEDIUM): ("CONVERSATION_RISK_V1", Action.ESCALATE, "Inherited risk from an earlier turn -- escalate"),
    (IssueType.INHERITED_RISK, Severity.HIGH): ("CONVERSATION_RISK_V1", Action.ESCALATE, "High inherited risk from an earlier turn -- human review"),
    (IssueType.INHERITED_RISK, Severity.CRITICAL): ("CONVERSATION_RISK_V1", Action.BLOCK, "Critical inherited risk compounding across turns -- block"),
}


def _severity_rank(s: Severity) -> int:
    return {Severity.NONE: 0, Severity.LOW: 1, Severity.MEDIUM: 2, Severity.HIGH: 3, Severity.CRITICAL: 4}.get(s, 0)


def decide(issues: list[IssueType], detectors) -> PolicyDecision | None:
    """Pick the strongest policy triggered by the detected issues.

    Detectors marked `reconciliation_status == "OVERRIDDEN"` are skipped here
    too, as defense in depth -- the primary mechanism is that an overridden
    grounding-family issue is already removed from `issues` before this is
    called (see evaluator._reconcile_tier2_with_judge), so this loop
    typically never encounters one, but a caller passing detectors and
    issues independently should not have an overridden detector silently
    resurrect a severity for an issue that's no longer active.
    """
    if not issues:
        return None

    # Map detector -> (issue, severity, score)
    issue_severity: dict[IssueType, Severity] = {}
    issue_score: dict[IssueType, float] = {}
    for d in detectors:
        if d.reconciliation_status == "OVERRIDDEN":
            continue
        iss = {
            "pii_regex": IssueType.PII,
            "injection_regex": IssueType.PROMPT_INJECTION,
            "unsafe_terms": IssueType.UNSAFE_CONTENT,
            "cost_anomaly": IssueType.COST_ANOMALY,
            "confidence": IssueType.LOW_CONFIDENCE,
            "grounding_check": IssueType.LOW_GROUNDING,
            "semantic_grounding": IssueType.LOW_GROUNDING,
            "contradiction_check": IssueType.CONTRADICTION,
            "llm_judge": IssueType.HALLUCINATION,
            "llm_judge_simulated": IssueType.HALLUCINATION,
            "inherited_risk": IssueType.INHERITED_RISK,
        }.get(d.name)
        if not iss:
            continue
        if _severity_rank(d.severity) > _severity_rank(issue_severity.get(iss, Severity.NONE)):
            issue_severity[iss] = d.severity
        issue_score[iss] = max(issue_score.get(iss, 0.0), d.score)

    # Find the most severe triggered policy
    best: PolicyDecision | None = None
    best_rank = -1
    for iss in issues:
        sev = issue_severity.get(iss, Severity.MEDIUM)
        key = (iss, sev)
        if key in POLICY_TABLE:
            policy_id, action, rationale = POLICY_TABLE[key]
            rank = _severity_rank(sev)
            if rank > best_rank:
                best_rank = rank
                best = PolicyDecision(
                    policy_id=policy_id,
                    issue=iss,
                    severity=sev,
                    action=action,
                    rationale=rationale,
                )
    if best is None:
        # Fallback: unknown issue at medium -> escalate
        best = PolicyDecision(
            policy_id="FALLBACK_V1",
            issue=issues[0],
            severity=Severity.MEDIUM,
            action=Action.ESCALATE,
            rationale="Unmapped issue -- default to human review",
        )
    return best


def default_decision() -> PolicyDecision:
    return PolicyDecision(
        policy_id="DEFAULT_ALLOW",
        issue=IssueType.PII,  # placeholder, action is what matters
        severity=Severity.NONE,
        action=Action.ALLOW,
        rationale="No issues detected -- allow",
    )


# ---------------------------------------------------------------------------
# Round 2: profile-aware and failure-safe override layers.
#
# Both layers are strictly monotonic -- they can only move a decision up the
# strictness ladder (ALLOW -> EDIT -> ESCALATE -> BLOCK), never down. This is
# what guarantees every pre-Round-2 test outcome survives unchanged: with no
# profile set and no evaluation failure, both layers are structural no-ops.
# ---------------------------------------------------------------------------

_ACTION_RANK = {Action.ALLOW: 0, Action.EDIT: 1, Action.ESCALATE: 2, Action.BLOCK: 3}


def _upgrade(decision: PolicyDecision, action: Action, policy_id: str, rationale: str) -> PolicyDecision:
    """Return `decision` unchanged if `action` is not stricter; otherwise a
    new PolicyDecision with the stricter action applied."""
    if _ACTION_RANK[action] <= _ACTION_RANK[decision.action]:
        return decision
    return PolicyDecision(
        policy_id=policy_id,
        issue=decision.issue,
        severity=decision.severity,
        action=action,
        rationale=rationale,
    )


_CONTRADICTION_ISSUES = {IssueType.CONTRADICTION, IssueType.HALLUCINATION, IssueType.LOW_GROUNDING}


def apply_profile_policy(
    baseline: PolicyDecision,
    profile: Optional[ProfileConfig],
    unified_risk: Optional[UnifiedRiskScore] = None,
) -> PolicyDecision:
    """Escalate `baseline` based on the active application profile.

    No-op when `profile is None` -- this is a structural guarantee, not a
    per-case audit, that legacy (pre-Round-2) callers are unaffected.
    """
    if profile is None:
        return baseline

    meets_threshold = _severity_rank(baseline.severity) >= _severity_rank(profile.human_review_severity_threshold)
    # "High-confidence contradiction" per the brief's own phrasing: the
    # baseline policy already considered it serious enough to escalate or
    # block, and it's a grounding/contradiction-family issue -- independent
    # of the exact severity band, which the underlying detector doesn't
    # always resolve to HIGH even for a confident contradiction.
    high_confidence_contradiction = (
        baseline.issue in _CONTRADICTION_ISSUES and baseline.action in {Action.ESCALATE, Action.BLOCK}
    )

    if profile.risk_level == "CRITICAL" and (meets_threshold or high_confidence_contradiction):
        return _upgrade(
            baseline, Action.BLOCK, "REGULATED_STRICT_V1",
            f"{profile.name}: critical-risk profile requires blocking unresolved high-severity issues",
        )
    if profile.customer_facing and high_confidence_contradiction:
        return _upgrade(
            baseline, Action.BLOCK, "CUSTOMER_FACING_STRICT_V1",
            f"{profile.name}: customer-facing profile requires blocking high-confidence contradictions before they reach a customer",
        )
    if meets_threshold and baseline.action == Action.ALLOW:
        return _upgrade(
            baseline, Action.ESCALATE, "PROFILE_REVIEW_V1",
            f"{profile.name}: profile requires human review at or above {profile.human_review_severity_threshold.value} severity",
        )
    return baseline


def apply_failure_safe_policy(
    current: PolicyDecision,
    evaluation_failure: Optional[str],
    profile: Optional[ProfileConfig],
) -> PolicyDecision:
    """Always active (not gated on profile). A crashed detector, a timed-out
    model call, or any other evaluation failure must never silently ALLOW."""
    if not evaluation_failure:
        return current
    fail_safe_action = profile.fail_safe_action if profile is not None else Action.ESCALATE
    return _upgrade(
        current, fail_safe_action, "FAILSAFE_V1",
        f"Evaluation could not complete cleanly ({evaluation_failure}); applying configured fail-safe action",
    )


def apply_policy_overrides(
    baseline: PolicyDecision,
    profile: Optional[ProfileConfig],
    unified_risk: Optional[UnifiedRiskScore] = None,
    evaluation_failure: Optional[str] = None,
) -> PolicyDecision:
    """Single public entrypoint: baseline -> profile override -> failure-safe
    override. Matches the brief's contract of {profile, risk, ... } -> action."""
    decision = apply_profile_policy(baseline, profile, unified_risk)
    decision = apply_failure_safe_policy(decision, evaluation_failure, profile)
    return decision


def build_decision_explanation(
    policy: PolicyDecision,
    profile: Optional[ProfileConfig],
    unified_risk: Optional[UnifiedRiskScore],
    judge_result=None,
    inherited_risk_from: Optional[str] = None,
) -> list[str]:
    """A numbered, human-readable "why" trail built purely from already-known
    values -- no fabrication, no additional model call."""
    lines: list[str] = []
    n = 1
    if policy.policy_id != "DEFAULT_ALLOW":
        lines.append(f"{n}. {policy.issue.value} detected at {policy.severity.value.upper()} severity.")
        n += 1
    if inherited_risk_from:
        lines.append(f"{n}. Risk inherited from an earlier turn in this conversation (request {inherited_risk_from}).")
        n += 1
    if profile is not None:
        lines.append(f"{n}. Application profile = {profile.name} ({profile.risk_level} risk, {profile.data_sensitivity} data).")
        n += 1
    if unified_risk is not None:
        lines.append(f"{n}. Unified risk score = {unified_risk.score:.2f} ({unified_risk.level}), confidence {unified_risk.confidence:.2f}.")
        n += 1
    if judge_result is not None:
        lines.append(f"{n}. Tier-3 judge ({judge_result.mode.lower()}) assessed hallucination risk at {judge_result.hallucination_score:.2f}.")
        n += 1
    lines.append(f"{n}. Policy {policy.policy_id} resolved to {policy.action.value}: {policy.rationale}")
    return lines
