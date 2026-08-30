"""Application risk profiles: the business context an AI response is used in.

Detection determines what risk exists; the profile determines how much
scrutiny that risk deserves and what action it warrants. Changing the active
profile changes real policy outcomes -- see policy_engine.apply_profile_policy.

Exact values here are the tunable configuration surface: adjust these dicts
to change behavior without touching pipeline or policy-engine code.
"""
from __future__ import annotations

from .schemas import Action, ProfileConfig, Severity

PROFILE_TABLE: dict[str, ProfileConfig] = {
    "customer_support": ProfileConfig(
        id="customer_support",
        name="Customer Support Assistant",
        risk_level="HIGH",
        data_sensitivity="CONFIDENTIAL",
        latency_budget="MEDIUM",
        customer_facing=True,
        description=(
            "Responses reach end customers directly. High risk, confidential "
            "customer data, human review required for high-risk outputs."
        ),
        always_invoke_judge=False,
        human_review_severity_threshold=Severity.HIGH,
        fail_safe_action=Action.EDIT,
    ),
    "internal_copilot": ProfileConfig(
        id="internal_copilot",
        name="Internal Knowledge Copilot",
        risk_level="MEDIUM",
        data_sensitivity="INTERNAL",
        latency_budget="LOW",
        customer_facing=False,
        description=(
            "Internal-only assistant for employees. Medium risk, internal "
            "data, human review required for uncertain/high-risk outputs."
        ),
        always_invoke_judge=False,
        human_review_severity_threshold=Severity.CRITICAL,
        fail_safe_action=Action.EDIT,
    ),
    "regulated_decision_support": ProfileConfig(
        id="regulated_decision_support",
        name="Regulated Decision Support",
        risk_level="CRITICAL",
        data_sensitivity="RESTRICTED",
        latency_budget="HIGH",
        customer_facing=False,
        description=(
            "Supports decisions in a regulated domain (e.g. finance, "
            "healthcare, legal). Critical risk, restricted data, independent "
            "verification and human review required for critical decisions."
        ),
        always_invoke_judge=True,
        human_review_severity_threshold=Severity.MEDIUM,
        fail_safe_action=Action.EDIT,
    ),
}

# Used by unified_risk_score to weight application criticality into the
# single normalized risk number.
PROFILE_CRITICALITY: dict[str, float] = {
    "LOW": 0.0,
    "MEDIUM": 0.33,
    "HIGH": 0.66,
    "CRITICAL": 1.0,
}


def get_profile(profile_id: str | None) -> ProfileConfig | None:
    if not profile_id:
        return None
    return PROFILE_TABLE.get(profile_id)


def profile_criticality(profile: ProfileConfig | None) -> float:
    if profile is None:
        return 0.0
    return PROFILE_CRITICALITY.get(profile.risk_level, 0.0)
