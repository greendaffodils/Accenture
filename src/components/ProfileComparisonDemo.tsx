import { useEffect, useState } from "react";
import { GitCompareArrows, Loader2 } from "lucide-react";
import type { PipelineResult, ProfileConfig } from "../types";
import { getProfiles, submitRequest } from "../api";
import { ActionBadge } from "./ActionBadge";

const FIXED_PROMPT = "Confirm the refund status for this customer.";
const FIXED_CONTEXT = "Refund request status: PENDING MANAGER APPROVAL.";

interface ComparisonRow {
  profile: ProfileConfig;
  result: PipelineResult;
}

export function ProfileComparisonDemo() {
  const [profiles, setProfiles] = useState<ProfileConfig[]>([]);
  const [rows, setRows] = useState<ComparisonRow[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getProfiles()
      .then(setProfiles)
      .catch((e) => console.error("Failed to load profiles for comparison demo", e));
  }, []);

  async function run() {
    setLoading(true);
    setError(null);
    setRows(null);
    try {
      const results = await Promise.all(
        profiles.map((p) =>
          submitRequest({
            prompt: FIXED_PROMPT,
            context: FIXED_CONTEXT,
            application: "refund-bot",
            application_profile: p.id,
          }),
        ),
      );
      setRows(profiles.map((profile, i) => ({ profile, result: results[i] })));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Comparison failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="rounded-lg border border-indigo-200 bg-indigo-50/30 p-4">
      <div className="mb-2 flex items-center gap-2">
        <GitCompareArrows className="h-4 w-4 text-indigo-600" />
        <h3 className="text-sm font-semibold text-indigo-900">Same AI Output, Different Business Context</h3>
      </div>
      <p className="mb-3 text-xs text-slate-600">
        One fixed response -- <span className="font-medium">"{FIXED_PROMPT}"</span> against context{" "}
        <span className="font-medium">"{FIXED_CONTEXT}"</span>, with the model claiming the refund was already
        approved -- run through all three application profiles. The policy decision differs by profile; the
        detected risk does not.
      </p>
      <button
        onClick={run}
        disabled={loading || profiles.length === 0}
        className="mb-3 flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
      >
        {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <GitCompareArrows className="h-3.5 w-3.5" />}
        {loading ? "Running comparison..." : "Run Comparison"}
      </button>

      {error && <p className="mb-2 text-xs text-rose-600">{error}</p>}

      {rows && (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          {rows.map(({ profile, result }) => (
            <div key={profile.id} className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm">
              <span className="block text-[11px] font-semibold text-slate-700">{profile.name}</span>
              <div className="mt-1.5">
                <ActionBadge action={result.status} size="sm" />
              </div>
              <p className="mt-1.5 font-mono text-[10px] text-slate-400">{result.policy?.policy_id ?? "DEFAULT_ALLOW"}</p>
              <p className="mt-1 text-[11px] text-slate-500">{result.policy?.rationale}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
