import { ArrowDown, CheckCircle2, CircleDashed, TriangleAlert, XCircle } from "lucide-react";
import type { EvaluationStep } from "../types";

function statusIcon(status: string, invoked: boolean) {
  if (!invoked) return <CircleDashed className="h-4 w-4 text-slate-300" />;
  if (status === "pass") return <CheckCircle2 className="h-4 w-4 text-emerald-500" />;
  if (status === "warn") return <TriangleAlert className="h-4 w-4 text-amber-500" />;
  return <XCircle className="h-4 w-4 text-rose-500" />;
}

export function EvaluationPath({ steps }: { steps: EvaluationStep[] }) {
  const invoked = steps.filter((s) => s.invoked);
  const totalTiers = 3;
  const earlyExit = steps.some((s) => s.label === "EARLY EXIT");

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <span className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700">
          {invoked.length} of {totalTiers} evaluation tiers used
        </span>
        <span className="text-[11px] font-medium text-slate-500">
          {earlyExit ? "Early exit - deep evaluation avoided" : "Deeper evaluation was conditional"}
        </span>
      </div>
      <div className="space-y-2">
        {steps.map((step, i) => (
          <div key={`${step.label}-${i}`}>
            <div className="flex items-start gap-3">
              <div className="mt-0.5">{statusIcon(step.status, step.invoked)}</div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-semibold text-slate-800">{step.label}</span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[9px] font-bold text-slate-500">
                    {step.cost_category}
                  </span>
                  {!step.invoked && (
                    <span className="text-[10px] font-semibold text-slate-400">SKIPPED</span>
                  )}
                </div>
                <p className="text-[11px] text-slate-500">
                  {step.invoked ? step.detail : step.skipped_reason ?? step.detail}
                </p>
              </div>
            </div>
            {i < steps.length - 1 && (
              <div className="ml-2.5 py-1 text-slate-300">
                <ArrowDown className="h-3.5 w-3.5" />
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
