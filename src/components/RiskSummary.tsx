import type { UnifiedRiskScore } from "../types";

const levelColor: Record<UnifiedRiskScore["level"], string> = {
  LOW: "text-emerald-600 bg-emerald-50 border-emerald-200",
  MEDIUM: "text-amber-600 bg-amber-50 border-amber-200",
  HIGH: "text-orange-600 bg-orange-50 border-orange-200",
  CRITICAL: "text-rose-600 bg-rose-50 border-rose-200",
};

const FACTOR_LABEL: Record<string, string> = {
  pii_leakage: "PII leakage",
  grounding: "Grounding / contradiction",
  safety_policy: "Safety / policy",
  cost_anomaly: "Cost anomaly",
  judge_confidence: "Judge assessment",
  app_criticality: "Application criticality",
  evidence_confidence: "Evidence confidence",
};

export function RiskSummary({ risk }: { risk: UnifiedRiskScore | null }) {
  if (!risk) return null;

  const topFactors = risk.factors.filter((f) => f.contribution > 0).slice(0, 5);

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-center justify-between">
        <div>
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Unified Risk Score</span>
          <p className="text-2xl font-bold text-slate-800">{risk.score.toFixed(2)}</p>
        </div>
        <span className={`rounded border px-2.5 py-1 text-xs font-bold ${levelColor[risk.level]}`}>
          {risk.level}
        </span>
      </div>
      <p className="mt-1 text-[11px] text-slate-500">Confidence {(risk.confidence * 100).toFixed(0)}%</p>

      {topFactors.length > 0 && (
        <div className="mt-3 space-y-1.5 border-t border-slate-100 pt-3">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Risk Factors</span>
          {topFactors.map((f) => (
            <div key={f.factor} className="flex items-center justify-between text-xs">
              <span className="text-slate-600">{FACTOR_LABEL[f.factor] ?? f.factor}</span>
              <span className="font-semibold text-slate-700">+{f.contribution.toFixed(2)}</span>
            </div>
          ))}
        </div>
      )}

      <p className="mt-3 border-t border-slate-100 pt-2 text-[10px] italic text-slate-400">{risk.disclaimer}</p>
    </div>
  );
}
