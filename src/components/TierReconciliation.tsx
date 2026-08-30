import { ArrowDown, CheckCircle2, HelpCircle, ShieldCheck, TriangleAlert } from "lucide-react";
import type { DetectorResult } from "../types";

const GROUNDING_DETECTOR_NAMES = new Set(["grounding_check", "semantic_grounding", "contradiction_check"]);

const statusMeta: Record<string, { label: string; className: string; icon: JSX.Element }> = {
  OVERRIDDEN: {
    label: "OVERRIDDEN",
    className: "border-emerald-200 bg-emerald-50 text-emerald-700",
    icon: <ShieldCheck className="h-3.5 w-3.5" />,
  },
  CONFIRMED: {
    label: "CONFIRMED",
    className: "border-rose-200 bg-rose-50 text-rose-700",
    icon: <TriangleAlert className="h-3.5 w-3.5" />,
  },
  UNCERTAIN: {
    label: "UNCERTAIN",
    className: "border-amber-200 bg-amber-50 text-amber-700",
    icon: <HelpCircle className="h-3.5 w-3.5" />,
  },
};

export function TierReconciliation({ detectors }: { detectors: DetectorResult[] }) {
  const reconciled = detectors.filter(
    (d) => GROUNDING_DETECTOR_NAMES.has(d.name) && d.reconciliation_status !== "ACTIVE",
  );
  if (!reconciled.length) return null;

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <span className="mb-2 block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
        Tier 2 → Tier 3 Reconciliation
      </span>
      <p className="mb-3 text-[11px] text-slate-500">
        Tier 2 is a cheap screening pass and can misfire. When Tier 3 was invoked to resolve it, its verdict
        -- not the raw Tier 2 flag -- feeds the policy decision below.
      </p>
      <div className="space-y-3">
        {reconciled.map((d, i) => {
          const meta = statusMeta[d.reconciliation_status] ?? statusMeta.UNCERTAIN;
          return (
            <div key={`${d.name}-${i}`} className="space-y-1.5">
              <div className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-300" />
                <div className="min-w-0">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    Tier 2 detected
                  </span>
                  <p className="text-xs text-slate-600">{d.detail}</p>
                </div>
              </div>
              <div className="ml-1.5 text-slate-300">
                <ArrowDown className="h-3 w-3" />
              </div>
              <div className="flex items-start gap-2">
                <span
                  className={`flex shrink-0 items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-bold ${meta.className}`}
                >
                  {meta.icon}
                  {meta.label}
                </span>
                <p className="text-xs text-slate-600">
                  {d.override_reason ?? "Tier-3 judge confirmed this finding; it remains active."}
                </p>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
