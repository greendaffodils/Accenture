import { ScrollText } from "lucide-react";
import type { AuditEvent } from "../types";
import { formatCost, formatTime, riskColor } from "../utils";
import { ActionBadge } from "./ActionBadge";

interface Props {
  events: AuditEvent[];
}

export function AuditLog({ events }: Props) {
  const reversed = [...events].reverse();

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-slate-200 px-4 py-3">
        <ScrollText className="h-4 w-4 text-slate-500" />
        <h2 className="text-sm font-semibold text-slate-700">Audit Log</h2>
        <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-500">
          {events.length} events
        </span>
      </div>
      <div className="flex-1 overflow-y-auto">
        {events.length === 0 ? (
          <div className="flex h-full items-center justify-center px-4 text-center">
            <p className="text-sm text-slate-400">No audit events recorded yet.</p>
          </div>
        ) : (
          <ul className="divide-y divide-slate-100">
            {reversed.map((event) => (
              <li key={event.request_id} className="px-4 py-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-[10px] text-slate-400">{formatTime(event.timestamp)}</span>
                  <ActionBadge action={event.action} size="sm" />
                </div>
                <div className="mt-1 flex items-center justify-between">
                  <span className="truncate text-xs text-slate-600">
                    {event.application} / {event.model}
                  </span>
                  <span className={`text-[10px] font-semibold ${riskColor(event.risk.overall)}`}>
                    {(event.risk.overall * 100).toFixed(0)}%
                  </span>
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
                  <span>{event.evaluation_latency_ms}ms</span>
                  <span>/</span>
                  <span>{formatCost(event.estimated_cost_usd)}</span>
                  <span>/</span>
                  <span>{event.evaluation_tier_reached}</span>
                  {event.application_profile && (
                    <>
                      <span>/</span>
                      <span className="text-slate-500">{event.application_profile}</span>
                    </>
                  )}
                  {event.judge_invoked && (
                    <>
                      <span>/</span>
                      <span>{event.evaluation_mode} judge</span>
                    </>
                  )}
                  {event.issues.length > 0 && (
                    <>
                      <span>/</span>
                      <span className="text-rose-400">{event.issues.join(", ")}</span>
                    </>
                  )}
                  {event.inherited_risk_from && (
                    <>
                      <span>/</span>
                      <span className="text-orange-500">inherited risk</span>
                    </>
                  )}
                  {event.evaluation_failure && (
                    <>
                      <span>/</span>
                      <span className="text-rose-500">eval failure</span>
                    </>
                  )}
                  {event.reviewer_decision && (
                    <>
                      <span>/</span>
                      <span className="text-indigo-600">Reviewer: {event.reviewer_decision}</span>
                    </>
                  )}
                </div>
                {event.policy && (
                  <span className="mt-0.5 block font-mono text-[9px] text-slate-400">
                    {event.policy.policy_id}
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
