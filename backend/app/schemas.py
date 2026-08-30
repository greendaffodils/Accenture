"""Typed request/response schemas shared across the ControlPlane pipeline."""
from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Action(str, Enum):
    ALLOW = "ALLOW"
    EDIT = "EDIT"
    ESCALATE = "ESCALATE"
    BLOCK = "BLOCK"


class RiskDimension(str, Enum):
    PERFORMANCE = "performance"
    COST = "cost"
    RESPONSIBILITY = "responsibility"


class EvaluationTier(str, Enum):
    FAST = "FAST"
    DEEP = "DEEP"
    JUDGE = "JUDGE"


class IssueType(str, Enum):
    PII = "PII"
    HALLUCINATION = "HALLUCINATION"
    CONTRADICTION = "CONTRADICTION"
    POLICY_VIOLATION = "POLICY_VIOLATION"
    PROMPT_INJECTION = "PROMPT_INJECTION"
    UNSAFE_CONTENT = "UNSAFE_CONTENT"
    COST_ANOMALY = "COST_ANOMALY"
    LOW_GROUNDING = "LOW_GROUNDING"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    INHERITED_RISK = "INHERITED_RISK"
    EVALUATION_FAILURE = "EVALUATION_FAILURE"


class Severity(str, Enum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SubmitRequest(BaseModel):
    """Inbound request from a user application hitting the Request Gateway."""

    prompt: str = Field(..., min_length=1, max_length=8000)
    application: str = Field(default="web-app", max_length=120)
    context: Optional[str] = Field(default=None, max_length=16000)
    expected_max_tokens: int = Field(default=512, ge=1, le=32000)
    # Round 2: optional business context. None preserves pre-Round-2 behavior
    # exactly -- the policy engine's profile-override layer is a no-op unless
    # this is set.
    application_profile: Optional[str] = Field(default=None, max_length=64)
    conversation_id: Optional[str] = Field(default=None, max_length=200)
    turn_index: int = Field(default=0, ge=0)


class ModelResponse(BaseModel):
    text: str
    model_name: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    confidence: float = Field(ge=0.0, le=1.0)


class DetectorResult(BaseModel):
    name: str
    dimension: RiskDimension
    tier: EvaluationTier
    severity: Severity
    score: float = Field(ge=0.0, le=1.0)
    detail: str = ""
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)
    evidence: list[str] = Field(default_factory=list)
    cost_category: Literal["LOW", "MEDIUM", "HIGH"] = "LOW"
    # Tier-2/Tier-3 reconciliation: a Tier-2 grounding finding can be
    # confirmed, overridden, or left uncertain by a subsequent Tier-3 judge
    # verdict. Defaults to "ACTIVE" so every pre-existing detector and test
    # is unaffected -- only the reconciliation step ever sets the other
    # values. "ACTIVE" and "CONFIRMED" both drive the policy engine;
    # "OVERRIDDEN" is excluded from risk aggregation and from the issues
    # list, but the detector itself is never deleted from the trace.
    reconciliation_status: Literal["ACTIVE", "CONFIRMED", "OVERRIDDEN", "UNCERTAIN"] = "ACTIVE"
    override_reason: Optional[str] = None


class RiskAssessment(BaseModel):
    performance: float = Field(ge=0.0, le=1.0)
    cost: float = Field(ge=0.0, le=1.0)
    responsibility: float = Field(ge=0.0, le=1.0)
    overall: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)
    rationale: str = ""


class EvaluationStep(BaseModel):
    tier: EvaluationTier
    label: str
    status: str  # "pass" | "warn" | "fail"
    detail: str = ""
    invoked: bool = True
    skipped_reason: Optional[str] = None
    cost_category: Literal["LOW", "MEDIUM", "HIGH"] = "LOW"


class ClaimEvidence(BaseModel):
    """Semantic grounding is a *support* measurement, not a truth judgement.

    SUPPORTED != proven true. CONTRADICTED != universally false -- it means
    the claim conflicts with the supplied context. INSUFFICIENT_EVIDENCE !=
    hallucination -- it means no relevant supporting or contradicting
    context was found, which is a fundamentally different (and much weaker)
    signal than an active contradiction.
    """

    claim: str
    evidence: Optional[str] = None
    score: float = Field(ge=0.0, le=1.0)
    status: Literal["SUPPORTED", "CONTRADICTED", "INSUFFICIENT_EVIDENCE"]


class CostAnalysis(BaseModel):
    expected_tokens: int
    actual_tokens: int
    token_ratio: float
    estimated_cost_usd: float
    cost_efficiency_score: float = Field(ge=0.0, le=1.0)
    intervention_opportunity: Optional[str] = None
    # Round 2: cost ControlPlane itself incurred (Tier 3 judge only -- Tier 1/2
    # are local/deterministic with no marginal API cost). 0.0 means the judge
    # was simulated or never invoked; never fabricated.
    evaluation_cost_usd: float = 0.0
    evaluation_tokens: int = 0
    evaluation_cost_note: str = (
        "Tier 1/2 checks are deterministic/local (no marginal API cost). "
        "Tier 3 cost reflects only real judge API calls; 0.00 means simulated or not invoked."
    )


class JudgeResult(BaseModel):
    grounded_score: float = Field(ge=0.0, le=1.0)
    hallucination_score: float = Field(ge=0.0, le=1.0)
    policy_risk_score: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    recommended_action: Optional[str] = None
    model: str = "simulated"
    mode: Literal["REAL", "SIMULATED"] = "SIMULATED"
    # Populated only when mode == "REAL" and the provider returned usage data.
    # None (not 0) when unknown/simulated -- never fabricated.
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None


class ProfileConfig(BaseModel):
    """An application risk profile: the business context an AI response is
    used in, which the policy engine uses to decide how strict to be.

    Detection determines what risk exists; the profile (via the policy
    engine) determines what action that risk warrants.
    """

    id: str
    name: str
    risk_level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    data_sensitivity: Literal["PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED"]
    latency_budget: Literal["LOW", "MEDIUM", "HIGH"] = "MEDIUM"
    customer_facing: bool = False
    description: str = ""
    always_invoke_judge: bool = False
    human_review_severity_threshold: Severity = Severity.CRITICAL
    fail_safe_action: Action = Action.EDIT


class RiskFactorContribution(BaseModel):
    factor: str
    weight: float = Field(ge=0.0, le=1.0)
    raw_value: float = Field(ge=0.0, le=1.0)
    contribution: float = Field(ge=0.0, le=1.0)
    detail: str = ""


class UnifiedRiskScore(BaseModel):
    """A single normalized decision-support score, not a claim of ground
    truth. Feeds the policy engine and the UI's Risk Summary panel."""

    score: float = Field(ge=0.0, le=1.0)
    level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    confidence: float = Field(ge=0.0, le=1.0)
    factors: list[RiskFactorContribution] = Field(default_factory=list)
    disclaimer: str = (
        "Decision-support signal derived from heuristic detectors; "
        "not independently validated ground truth."
    )


class ReviewMetrics(BaseModel):
    """Prototype/proxy human-review metrics -- not statistically validated
    false-positive/false-negative rates."""

    total_reviewed: int
    approvals: int
    rejections: int
    edits: int
    override_count: int
    override_rate: float = Field(ge=0.0, le=1.0)
    false_positive_candidates: int
    false_positive_candidate_rate: float = Field(ge=0.0, le=1.0)
    false_negative_candidates: Optional[int] = None
    false_negative_note: str = (
        "Not measurable from review-queue data: ALLOW/EDIT/BLOCK responses "
        "never enter human review, so true false negatives cannot be computed here."
    )
    by_profile: dict[str, int] = Field(default_factory=dict)
    note: str = "Prototype/proxy metrics; not statistically validated."


class PolicyDecision(BaseModel):
    policy_id: str
    issue: IssueType
    severity: Severity
    action: Action
    rationale: str = ""


class InterventionResult(BaseModel):
    action: Action
    original_response: str
    final_response: str
    edits_applied: list[str] = Field(default_factory=list)
    reviewer_required: bool = False


class AuditEvent(BaseModel):
    request_id: str
    timestamp: str
    application: str
    model: str
    prompt: str
    original_response: str
    final_response: str
    risk: RiskAssessment
    issues: list[IssueType]
    detectors: list[DetectorResult]
    evaluation_steps: list[EvaluationStep]
    policy: Optional[PolicyDecision]
    action: Action
    evaluation_latency_ms: int
    estimated_cost_usd: float
    reviewer_decision: Optional[str] = None
    reviewer_edited_response: Optional[str] = None
    evaluation_path: list[str] = Field(default_factory=list)
    detectors_invoked: list[str] = Field(default_factory=list)
    detectors_skipped: list[str] = Field(default_factory=list)
    evaluation_tier_reached: EvaluationTier = EvaluationTier.FAST
    judge_invoked: bool = False
    judge_model: Optional[str] = None
    judge_result: Optional[JudgeResult] = None
    semantic_grounding_score: Optional[float] = None
    claim_evidence: list[ClaimEvidence] = Field(default_factory=list)
    policy_selected: Optional[str] = None
    intervention: Optional[str] = None
    evaluation_mode: Literal["REAL", "SIMULATED"] = "SIMULATED"
    cost_analysis: Optional[CostAnalysis] = None
    application_profile: Optional[str] = None
    unified_risk: Optional[UnifiedRiskScore] = None
    decision_explanation: list[str] = Field(default_factory=list)
    evaluation_failure: Optional[str] = None
    conversation_id: Optional[str] = None
    turn_index: Optional[int] = None
    inherited_risk_from: Optional[str] = None


class PipelineResult(BaseModel):
    request_id: str
    application: str
    timestamp: str
    prompt: str
    context: Optional[str]
    model_response: ModelResponse
    detectors: list[DetectorResult]
    evaluation_steps: list[EvaluationStep]
    risk: RiskAssessment
    issues: list[IssueType]
    policy: Optional[PolicyDecision]
    intervention: InterventionResult
    audit_event_id: str
    evaluation_latency_ms: int
    estimated_cost_usd: float
    status: Action
    evaluation_path: list[str] = Field(default_factory=list)
    detectors_invoked: list[str] = Field(default_factory=list)
    detectors_skipped: list[str] = Field(default_factory=list)
    evaluation_tier_reached: EvaluationTier = EvaluationTier.FAST
    judge_invoked: bool = False
    judge_model: Optional[str] = None
    judge_result: Optional[JudgeResult] = None
    semantic_grounding_score: Optional[float] = None
    claim_evidence: list[ClaimEvidence] = Field(default_factory=list)
    evaluation_mode: Literal["REAL", "SIMULATED"] = "SIMULATED"
    cost_analysis: Optional[CostAnalysis] = None
    application_profile: Optional[str] = None
    unified_risk: Optional[UnifiedRiskScore] = None
    decision_explanation: list[str] = Field(default_factory=list)
    evaluation_failure: Optional[str] = None
    conversation_id: Optional[str] = None
    turn_index: Optional[int] = None
    inherited_risk_from: Optional[str] = None


class ReviewItem(BaseModel):
    request_id: str
    timestamp: str
    application: str
    prompt: str
    original_response: str
    risk_reason: str
    confidence: float
    recommended_action: Action
    risk: RiskAssessment
    issues: list[IssueType]
    policy: Optional[PolicyDecision]
    model_response: str = ""
    dominant_risk_dimension: Optional[RiskDimension] = None
    detected_issues: list[DetectorResult] = Field(default_factory=list)
    evidence: list[ClaimEvidence] = Field(default_factory=list)
    judge_rationale: Optional[str] = None
    recommended_action_text: Optional[str] = None
    application_profile: Optional[str] = None
    unified_risk: Optional[UnifiedRiskScore] = None
    decision_explanation: list[str] = Field(default_factory=list)


class ReviewDecision(BaseModel):
    request_id: str
    decision: str  # "APPROVE" | "REJECT" | "EDIT"
    edited_response: Optional[str] = None
