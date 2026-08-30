import type { ProfileConfig } from "../types";

const sensitivityColor: Record<ProfileConfig["data_sensitivity"], string> = {
  PUBLIC: "text-slate-500",
  INTERNAL: "text-slate-600",
  CONFIDENTIAL: "text-amber-600",
  RESTRICTED: "text-rose-600",
};

const riskColor: Record<ProfileConfig["risk_level"], string> = {
  LOW: "text-emerald-600",
  MEDIUM: "text-amber-600",
  HIGH: "text-orange-600",
  CRITICAL: "text-rose-600",
};

export function ApplicationContext({ profile }: { profile: ProfileConfig | null }) {
  if (!profile) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
        <p className="text-xs text-slate-500">
          No application profile selected -- baseline policy applies (equivalent to pre-Round-2 behavior).
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
      <div className="flex items-center justify-between">
        <span className="text-sm font-semibold text-slate-700">{profile.name}</span>
      </div>
      <div className="mt-2 grid grid-cols-3 gap-2 text-[11px]">
        <div>
          <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">Risk</span>
          <span className={`font-bold ${riskColor[profile.risk_level]}`}>{profile.risk_level}</span>
        </div>
        <div>
          <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">Data</span>
          <span className={`font-bold ${sensitivityColor[profile.data_sensitivity]}`}>{profile.data_sensitivity}</span>
        </div>
        <div>
          <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">Customer-facing</span>
          <span className="font-bold text-slate-600">{profile.customer_facing ? "YES" : "NO"}</span>
        </div>
      </div>
      {profile.description && <p className="mt-2 text-[11px] text-slate-500">{profile.description}</p>}
    </div>
  );
}
