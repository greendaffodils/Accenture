import { useEffect, useState } from "react";
import { AlertTriangle, ArrowDown, Shield, ShieldAlert, ShieldCheck, ShieldX, Zap } from "lucide-react";
import type { AuditEvent, PipelineResult, ProfileConfig } from "../types";
import { getProfiles } from "../api";
import { formatCost, riskBg, riskColor, severityColor } from "../utils";
import { ActionBadge } from "./ActionBadge";
import { ApplicationContext } from "./ApplicationContext";
import { ClaimEvidence } from "./ClaimEvidence";
import { DecisionExplanation } from "./DecisionExplanation";
import { EvaluationPath } from "./EvaluationPath";
import { RiskSummary } from "./RiskSummary";
import { TierReconciliation } from "./TierReconciliation";

interface Props {
  result: PipelineResult | null;
  event: AuditEvent | null;
}

function actionIcon(action: string) {
  switch (action) {
    case "ALLOW":
      return <ShieldCheck className="h-4 w-4 text-emerald-500" />;
    case "EDIT":
      return <Shield className="h-4 w-4 text-amber-500" />;
    case "ESCALATE":
      return <ShieldAlert className="h-4 w-4 text-orange-500" />;
    case "BLOCK":
      return <ShieldX className="h-4 w-4 text-rose-500" />;
    default:
      return null;
  }
}

function RiskBar({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex items-center gap-2">
      <span className="w-24 text-xs font-medium text-slate-500">{label}</span>
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-100">
        <div className={`h-full rounded-full ${riskBg(value)}`} style={{ width: `${Math.max(2, value * 100)}%` }} />
      </div>
      <span className={`w-10 text-right text-xs font-semibold ${riskColor(value)}`}>
        {(value * 100).toFixed(0)}
      </span>
    </div>
  );
}

export function RequestDetail({ result, event }: Props) {
  const [profiles, setProfiles] = useState<ProfileConfig[]>([]);

  useEffect(() => {
    getProfiles()
      .then(setProfiles)
      .catch((e) => console.error("Failed to load application profiles", e));
  }, []);

  if (!result && !event) {
    return (
      <div className="flex h-full items-center justify-center px-8 text-center">
        <div>
          <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-indigo-50">
            <Zap className="h-7 w-7 text-indigo-300" />
          </div>
          <p className="text-sm font-medium text-slate-400">Select a request from the traffic list</p>
          <p className="mt-1 text-xs text-slate-400">or submit a new request to see the full pipeline</p>
        </div>
      </div>
    );
  }

  const data = result ?? event!;
  const status = result?.status ?? event?.action ?? "ALLOW";
  const context = result?.context ?? null;
  const original = result?.model_response?.text ?? event?.original_response ?? "";
  const final = result?.intervention?.final_response ?? event?.final_response ?? "";
  const editsApplied = result?.intervention?.edits_applied ?? [];
  const claimEvidence = result?.claim_evidence ?? event?.claim_evidence ?? [];
  const costAnalysis = result?.cost_analysis ?? event?.cost_analysis ?? null;
  const judgeResult = result?.judge_result ?? event?.judge_result ?? null;
  const showBeforeAfter = status === "EDIT" && original !== final;
  const profileId = result?.application_profile ?? event?.application_profile ?? null;
  const activeProfile = profiles.find((p) => p.id === profileId) ?? null;
  const unifiedRisk = result?.unified_risk ?? event?.unified_risk ?? null;
  const decisionExplanation = result?.decision_explanation ?? event?.decision_explanation ?? [];
  const evaluationFailure = result?.evaluation_failure ?? event?.evaluation_failure ?? null;
  const inheritedRiskFrom = result?.inherited_risk_from ?? event?.inherited_risk_from ?? null;

  return (
    <div className="flex h-full flex-col overflow-y-auto">
      <div className="border-b border-slate-200 px-5 py-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            {actionIcon(status)}
            <span className="text-sm font-semibold text-slate-700">Request Detail</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="font-mono text-[11px] text-slate-400">{data.request_id?.slice(0, 16)}</span>
            <ActionBadge action={status} size="sm" />
          </div>
        </div>
      </div>

      <div className="flex-1 space-y-4 p-5">
        {evaluationFailure && (
          <section className="rounded-lg border border-rose-300 bg-rose-50 p-3">
            <div className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <div>
                <span className="block text-[11px] font-semibold uppercase tracking-wider text-rose-700">
                  Evaluation Failure -- Fail-Safe Applied
                </span>
                <p className="mt-0.5 text-xs text-rose-700">{evaluationFailure}</p>
              </div>
            </div>
          </section>
        )}

        <section>
          <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Application Context</h3>
          <ApplicationContext profile={activeProfile} />
        </section>

        {inheritedRiskFrom && (
          <section className="rounded-lg border border-orange-200 bg-orange-50 p-3">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-orange-700">Inherited Risk</span>
            <p className="mt-0.5 text-xs text-orange-700">
              Source: an earlier turn in this conversation ({inheritedRiskFrom}). This response inherits that
              turn's unresolved risk rather than being evaluated in isolation.
            </p>
          </section>
        )}

        <section>
          <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">User Request</h3>
          <div className="rounded-lg border border-slate-200 bg-white shadow-sm px-4 py-3">
            <p className="text-sm text-slate-700">{data.prompt}</p>
            {context && (
              <div className="mt-2 border-t border-slate-100 pt-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Trusted Context</span>
                <p className="mt-0.5 text-xs text-slate-500">{context}</p>
              </div>
            )}
          </div>
        </section>

        <section>
          <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Model Response</h3>
          <div className="rounded-lg border border-slate-200 bg-white shadow-sm px-4 py-3">
            <p className="text-sm text-slate-700">{original}</p>
          </div>
        </section>

        {showBeforeAfter && (
          <section className="rounded-lg border border-amber-200 bg-amber-50/40 p-4">
            <h3 className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-amber-700">
              ControlPlane Intervention
            </h3>
            <div className="space-y-3">
              <div className="rounded-md border border-rose-200 bg-rose-50/50 px-3 py-2">
                <span className="block text-[10px] font-semibold uppercase tracking-wider text-rose-500">
                  Original Model Response
                </span>
                <p className="mt-1 text-sm text-slate-700">{original}</p>
              </div>
              <div className="flex items-center justify-center gap-2 text-amber-600">
                <ArrowDown className="h-4 w-4" />
                <span className="text-[10px] font-semibold uppercase tracking-wider">
                  {editsApplied.length ? editsApplied.join(", ") : "Policy intervention"}
                </span>
                <ArrowDown className="h-4 w-4" />
              </div>
              <div className="rounded-md border border-emerald-200 bg-emerald-50/50 px-3 py-2">
                <span className="block text-[10px] font-semibold uppercase tracking-wider text-emerald-600">
                  Final Response
                </span>
                <p className="mt-1 text-sm text-slate-700">{final}</p>
              </div>
            </div>
          </section>
        )}

        <section>
          <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Evaluation Path</h3>
          <EvaluationPath steps={data.evaluation_steps ?? []} />
        </section>

        <TierReconciliation detectors={data.detectors ?? []} />

        <section>
          <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Risk Assessment</h3>
          <div className="space-y-2 rounded-lg border border-slate-200 bg-white shadow-sm p-4">
            <RiskBar label="Performance" value={data.risk.performance} />
            <RiskBar label="Cost" value={data.risk.cost} />
            <RiskBar label="Responsibility" value={data.risk.responsibility} />
            <div className="mt-2 border-t border-slate-100 pt-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-600">Overall Risk</span>
                <span className={`text-sm font-bold ${riskColor(data.risk.overall)}`}>
                  {(data.risk.overall * 100).toFixed(0)}%
                </span>
              </div>
              <p className="mt-1 text-[11px] text-slate-500">{data.risk.rationale}</p>
            </div>
          </div>
        </section>

        {unifiedRisk && (
          <section>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Unified Risk Score</h3>
            <RiskSummary risk={unifiedRisk} />
          </section>
        )}

        {claimEvidence.length > 0 && (
          <section>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Claim Evidence</h3>
            <ClaimEvidence items={claimEvidence} />
          </section>
        )}

        {judgeResult && (
          <section>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Judge</h3>
            <div className="rounded-lg border border-slate-200 bg-white shadow-sm p-4">
              <div className="mb-2 flex items-center justify-between">
                <span className="font-mono text-xs font-semibold text-slate-700">{judgeResult.model}</span>
                <span className={`rounded px-2 py-0.5 text-[10px] font-bold ${judgeResult.mode === "REAL" ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>
                  {judgeResult.mode}
                </span>
              </div>
              <p className="text-xs text-slate-600">{judgeResult.rationale}</p>
              <div className="mt-2 grid grid-cols-3 gap-2 text-[10px] text-slate-500">
                <span>Grounded {(judgeResult.grounded_score * 100).toFixed(0)}%</span>
                <span>Risk {(judgeResult.hallucination_score * 100).toFixed(0)}%</span>
                <span>Confidence {(judgeResult.confidence * 100).toFixed(0)}%</span>
              </div>
            </div>
          </section>
        )}

        {data.issues && data.issues.length > 0 && (
          <section>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Detected Issues</h3>
            <div className="flex flex-wrap gap-2">
              {data.issues.map((issue, i) => (
                <span key={i} className="rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700">
                  {issue}
                </span>
              ))}
            </div>
          </section>
        )}

        {data.policy && (
          <section>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Policy</h3>
            <div className="rounded-lg border border-slate-200 bg-white shadow-sm p-4">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold text-slate-700">{data.policy.policy_id}</span>
                <span className={`text-xs font-semibold ${severityColor(data.policy.severity)}`}>
                  {data.policy.severity.toUpperCase()}
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-500">{data.policy.rationale}</p>
            </div>
          </section>
        )}

        {decisionExplanation.length > 0 && (
          <section>
            <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Decision Explanation</h3>
            <DecisionExplanation lines={decisionExplanation} />
          </section>
        )}

        <section>
          <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Action</h3>
          <div className="rounded-lg border border-slate-200 bg-white shadow-sm p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-600">ControlPlane Decision</span>
              <ActionBadge action={status} size="sm" />
            </div>
            {final && final !== original && !showBeforeAfter && (
              <p className="mt-3 rounded border border-emerald-100 bg-emerald-50 px-3 py-2 text-sm text-slate-700">
                {final}
              </p>
            )}
          </div>
        </section>

        <section>
          <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Cost And Latency</h3>
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-lg border border-slate-200 bg-white shadow-sm p-3">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Eval Latency</span>
              <p className="mt-0.5 text-lg font-semibold text-slate-700">{data.evaluation_latency_ms}<span className="ml-0.5 text-sm font-normal text-slate-400">ms</span></p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white shadow-sm p-3">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Model Cost</span>
              <p className="mt-0.5 text-lg font-semibold text-slate-700">{formatCost(data.estimated_cost_usd)}</p>
            </div>
            {costAnalysis && (
              <>
                <div className="rounded-lg border border-slate-200 bg-white shadow-sm p-3">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Observed Tokens</span>
                  <p className="mt-0.5 text-lg font-semibold text-slate-700">
                    {costAnalysis.actual_tokens}<span className="ml-1 text-sm font-normal text-slate-400">/ {costAnalysis.expected_tokens}</span>
                  </p>
                </div>
                <div className="rounded-lg border border-slate-200 bg-white shadow-sm p-3">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">Post-processing Optimization</span>
                  <p className="mt-1 text-sm font-medium leading-snug text-slate-700">
                    {costAnalysis.intervention_opportunity ?? "No optimization recommended"}
                  </p>
                </div>
              </>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
