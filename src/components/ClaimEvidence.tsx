import type { ClaimEvidence as ClaimEvidenceType } from "../types";

const statusClass: Record<ClaimEvidenceType["status"], string> = {
  SUPPORTED: "border-emerald-200 bg-emerald-50 text-emerald-700",
  INSUFFICIENT_EVIDENCE: "border-amber-200 bg-amber-50 text-amber-700",
  CONTRADICTED: "border-rose-200 bg-rose-50 text-rose-700",
};

const statusLabel: Record<ClaimEvidenceType["status"], string> = {
  SUPPORTED: "SUPPORTED",
  INSUFFICIENT_EVIDENCE: "INSUFFICIENT EVIDENCE",
  CONTRADICTED: "CONTRADICTED",
};

export function ClaimEvidence({ items }: { items: ClaimEvidenceType[] }) {
  if (!items.length) return null;

  return (
    <div className="space-y-2">
      {items.map((item, i) => (
        <div key={`${item.claim}-${i}`} className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
          <div className="mb-2 flex items-center justify-between gap-3">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              Claim
            </span>
            <span className={`rounded border px-2 py-0.5 text-[10px] font-bold ${statusClass[item.status]}`}>
              {statusLabel[item.status]}
            </span>
          </div>
          <p className="text-sm text-slate-700">{item.claim}</p>
          <div className="mt-2 border-t border-slate-100 pt-2">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              Evidence
            </span>
            <p className="mt-0.5 text-xs text-slate-500">
              {item.evidence ?? "No relevant supporting or contradicting statement found."}
            </p>
            <p className="mt-1 text-[10px] text-slate-400">
              Grounding match {(item.score * 100).toFixed(0)}% -- measures support, not proven truth
            </p>
          </div>
        </div>
      ))}
    </div>
  );
}
