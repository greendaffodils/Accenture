import { Activity, RefreshCw } from "lucide-react";
import type { AuditEvent } from "../types";
import { ActionBadge } from "./ActionBadge";
import { formatTime, riskBg } from "../utils";

interface Props {
  events: AuditEvent[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onRefresh: () => void;
  loading: boolean;
}

export function TrafficList({ events, selectedId, onSelect, onRefresh, loading }: Props) {
  const reversed = [...events].reverse();

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-slate-500" />
          <h2 className="text-sm font-semibold text-slate-700">Live AI Traffic</h2>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-500">
            {events.length}
          </span>
        </div>
        <button
          onClick={onRefresh}
          disabled={loading}
          className="rounded-md p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-600 disabled:opacity-40"
          title="Refresh"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
        </button>
      </div>
      <div className="flex-1 overflow-y-auto">
        {reversed.length === 0 ? (
          <div className="flex h-full items-center justify-center px-4 text-center">
            <p className="text-sm text-slate-400">
              No traffic yet. Submit a request to see it here.
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-slate-100">
            {reversed.map((event) => (
              <li key={event.request_id}>
                <button
                  onClick={() => onSelect(event.request_id)}
                  className={`flex w-full flex-col gap-1 px-4 py-3 text-left transition hover:bg-slate-50 ${
                    selectedId === event.request_id
                      ? "border-l-2 border-l-indigo-500 bg-indigo-50/60"
                      : "border-l-2 border-l-transparent"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[11px] text-slate-400">
                      {formatTime(event.timestamp)}
                    </span>
                    <ActionBadge action={event.action} size="sm" />
                  </div>
                  <span className="truncate text-xs font-medium text-slate-700">
                    {event.application}
                  </span>
                  <span className="truncate text-xs text-slate-500">
                    {event.prompt}
                  </span>
                  <div className="flex items-center gap-2">
                    <div className="h-1 flex-1 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className={`h-full rounded-full ${riskBg(event.risk.overall)}`}
                        style={{ width: `${Math.max(3, event.risk.overall * 100)}%` }}
                      />
                    </div>
                    <span className="text-[10px] font-medium text-slate-500">
                      {(event.risk.overall * 100).toFixed(0)}%
                    </span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
