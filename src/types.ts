export type ActionType = "ALLOW" | "EDIT" | "ESCALATE" | "BLOCK";
export type RiskDimensionType = "performance" | "cost" | "responsibility";
export type EvaluationTierType = "FAST" | "DEEP" | "JUDGE";
export type IssueTypeType =
  | "PII"
  | "HALLUCINATION"
  | "CONTRADICTION"
  | "POLICY_VIOLATION"
  | "PROMPT_INJECTION"
  | "UNSAFE_CONTENT"
  | "COST_ANOMALY"
  | "LOW_GROUNDING"
  | "LOW_CONFIDENCE"
  | "INHERITED_RISK"
  | "EVALUATION_FAILURE";
export type SeverityType = "none" | "low" | "medium" | "high" | "critical";
export type RiskLevelType = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export interface ModelResponse {
  text: string;
  model_name: string;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  confidence: number;
}

export type ReconciliationStatusType = "ACTIVE" | "CONFIRMED" | "OVERRIDDEN" | "UNCERTAIN";

export interface DetectorResult {
  name: string;
  dimension: RiskDimensionType;
  tier: EvaluationTierType;
  severity: SeverityType;
  score: number;
  detail: string;
  confidence: number;
  evidence: string[];
  cost_category: "LOW" | "MEDIUM" | "HIGH";
  reconciliation_status: ReconciliationStatusType;
  override_reason: string | null;
}

export interface EvaluationStep {
  tier: EvaluationTierType;
  label: string;
  status: string;
  detail: string;
  invoked: boolean;
  skipped_reason: string | null;
  cost_category: "LOW" | "MEDIUM" | "HIGH";
}

export interface RiskAssessment {
  performance: number;
  cost: number;
  responsibility: number;
  overall: number;
  confidence: number;
  rationale: string;
}

export interface ClaimEvidence {
  claim: string;
  evidence: string | null;
  score: number;
  status: "SUPPORTED" | "CONTRADICTED" | "INSUFFICIENT_EVIDENCE";
}

export interface CostAnalysis {
  expected_tokens: number;
  actual_tokens: number;
  token_ratio: number;
  estimated_cost_usd: number;
  cost_efficiency_score: number;
  intervention_opportunity: string | null;
  evaluation_cost_usd: number;
  evaluation_tokens: number;
  evaluation_cost_note: string;
}

export interface JudgeResult {
  grounded_score: number;
  hallucination_score: number;
  policy_risk_score: number;
  confidence: number;
  rationale: string;
  recommended_action: string | null;
  model: string;
  mode: "REAL" | "SIMULATED";
  input_tokens: number | null;
  output_tokens: number | null;
}

export interface ProfileConfig {
  id: string;
  name: string;
  risk_level: RiskLevelType;
  data_sensitivity: "PUBLIC" | "INTERNAL" | "CONFIDENTIAL" | "RESTRICTED";
  latency_budget: "LOW" | "MEDIUM" | "HIGH";
  customer_facing: boolean;
  description: string;
  always_invoke_judge: boolean;
  human_review_severity_threshold: SeverityType;
  fail_safe_action: ActionType;
}

export interface RiskFactorContribution {
  factor: string;
  weight: number;
  raw_value: number;
  contribution: number;
  detail: string;
}

export interface UnifiedRiskScore {
  score: number;
  level: RiskLevelType;
  confidence: number;
  factors: RiskFactorContribution[];
  disclaimer: string;
}

export interface ReviewMetrics {
  total_reviewed: number;
  approvals: number;
  rejections: number;
  edits: number;
  override_count: number;
  override_rate: number;
  false_positive_candidates: number;
  false_positive_candidate_rate: number;
  false_negative_candidates: number | null;
  false_negative_note: string;
  by_profile: Record<string, number>;
  note: string;
}

export interface PolicyDecision {
  policy_id: string;
  issue: IssueTypeType;
  severity: SeverityType;
  action: ActionType;
  rationale: string;
}

export interface InterventionResult {
  action: ActionType;
  original_response: string;
  final_response: string;
  edits_applied: string[];
  reviewer_required: boolean;
}

export interface PipelineResult {
  request_id: string;
  application: string;
  timestamp: string;
  prompt: string;
  context: string | null;
  model_response: ModelResponse;
  detectors: DetectorResult[];
  evaluation_steps: EvaluationStep[];
  risk: RiskAssessment;
  issues: IssueTypeType[];
  policy: PolicyDecision | null;
  intervention: InterventionResult;
  audit_event_id: string;
  evaluation_latency_ms: number;
  estimated_cost_usd: number;
  status: ActionType;
  evaluation_path: string[];
  detectors_invoked: string[];
  detectors_skipped: string[];
  evaluation_tier_reached: EvaluationTierType;
  judge_invoked: boolean;
  judge_model: string | null;
  judge_result: JudgeResult | null;
  semantic_grounding_score: number | null;
  claim_evidence: ClaimEvidence[];
  evaluation_mode: "REAL" | "SIMULATED";
  cost_analysis: CostAnalysis | null;
  application_profile: string | null;
  unified_risk: UnifiedRiskScore | null;
  decision_explanation: string[];
  evaluation_failure: string | null;
  conversation_id: string | null;
  turn_index: number | null;
  inherited_risk_from: string | null;
}

export interface AuditEvent {
  request_id: string;
  timestamp: string;
  application: string;
  model: string;
  prompt: string;
  original_response: string;
  final_response: string;
  risk: RiskAssessment;
  issues: IssueTypeType[];
  detectors: DetectorResult[];
  evaluation_steps: EvaluationStep[];
  policy: PolicyDecision | null;
  action: ActionType;
  evaluation_latency_ms: number;
  estimated_cost_usd: number;
  reviewer_decision: string | null;
  reviewer_edited_response: string | null;
  evaluation_path: string[];
  detectors_invoked: string[];
  detectors_skipped: string[];
  evaluation_tier_reached: EvaluationTierType;
  judge_invoked: boolean;
  judge_model: string | null;
  judge_result: JudgeResult | null;
  semantic_grounding_score: number | null;
  claim_evidence: ClaimEvidence[];
  policy_selected: string | null;
  intervention: string | null;
  evaluation_mode: "REAL" | "SIMULATED";
  cost_analysis: CostAnalysis | null;
  application_profile: string | null;
  unified_risk: UnifiedRiskScore | null;
  decision_explanation: string[];
  evaluation_failure: string | null;
  conversation_id: string | null;
  turn_index: number | null;
  inherited_risk_from: string | null;
}

export interface ReviewItem {
  request_id: string;
  timestamp: string;
  application: string;
  prompt: string;
  original_response: string;
  risk_reason: string;
  confidence: number;
  recommended_action: ActionType;
  risk: RiskAssessment;
  issues: IssueTypeType[];
  policy: PolicyDecision | null;
  model_response: string;
  dominant_risk_dimension: RiskDimensionType | null;
  detected_issues: DetectorResult[];
  evidence: ClaimEvidence[];
  judge_rationale: string | null;
  recommended_action_text: string | null;
  application_profile: string | null;
  unified_risk: UnifiedRiskScore | null;
  decision_explanation: string[];
}

export interface SubmitRequestPayload {
  prompt: string;
  application?: string;
  context?: string;
  expected_max_tokens?: number;
  application_profile?: string;
  conversation_id?: string;
  turn_index?: number;
}
