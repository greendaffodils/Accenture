import { useState } from "react";
import { Inbox, Check, X, Edit3 } from "lucide-react";
import type { ReviewItem } from "../types";
import { ActionBadge } from "./ActionBadge";
import { submitReviewDecision } from "../api";
import { formatTime, riskColor } from "../utils";

interface Props {
  items: ReviewItem[];
  onDecided: () => void;
}

export function ReviewQueue({ items, onDecided }: Props) {
  const [busy, setBusy] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [editText, setEditText] = useState("");

  async function decide(requestId: string, decision: string) {
    setBusy(requestId);
    try {
      await submitReviewDecision(requestId, decision, decision === "EDIT" ? editText : undefined);
      onDecided();
    } catch (e) {
      console.error(e);
    } finally {
      setBusy(null);
      setEditing(null);
      setEditText("");
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-slate-200 px-4 py-3">
        <Inbox className="h-4 w-4 text-slate-500" />
        <h2 className="text-sm font-semibold text-slate-700">Human Review Queue</h2>
        <span className="rounded-full bg-orange-50 px-2 py-0.5 text-[10px] font-medium text-orange-600">
          {items.length} pending
        </span>
      </div>
      <div className="flex-1 overflow-y-auto">
        {items.length === 0 ? (
          <div className="flex h-full items-center justify-center px-4 text-center">
            <p className="text-sm text-slate-400">
              No items awaiting review.
            </p>
          </div>
        ) : (
          <ul className="space-y-3 p-3">
            {items.map((item) => (
              <li
                key={item.request_id}
                className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm"
              >
                <div className="mb-2 flex items-center justify-between">
                  <span className="font-mono text-[10px] text-slate-400">
                    {formatTime(item.timestamp)}
                  </span>
                  <div className="flex items-center gap-1.5">
                    {item.application_profile && (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[9px] font-semibold text-slate-500">
                        {item.application_profile}
                      </span>
                    )}
                    <ActionBadge action={item.recommended_action} size="sm" />
                  </div>
                </div>
                <div className="mb-2">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    Request
                  </span>
                  <p className="text-xs text-slate-700">{item.prompt}</p>
                </div>
                <div className="mb-2">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                    Model Response
                  </span>
                  <p className="rounded border border-slate-100 bg-slate-50 px-2 py-1.5 text-xs text-slate-600">
                    {item.original_response}
                  </p>
                </div>
                <div className="mb-3 flex items-center justify-between text-xs">
                  <span className="text-slate-500">{item.risk_reason}</span>
                  <span className={`font-semibold ${riskColor(item.confidence)}`}>
                    Risk: {(item.confidence * 100).toFixed(0)}%
                  </span>
                </div>
                <div className="mb-2 grid grid-cols-3 gap-2 text-[10px] text-slate-500">
                  <span>Dominant: {item.dominant_risk_dimension ?? "unknown"}</span>
                  <span>Issues: {item.issues.join(", ")}</span>
                  <span>Action: {item.recommended_action_text ?? item.recommended_action}</span>
                </div>
                {item.evidence.length > 0 && (
                  <div className="mb-2 rounded border border-slate-100 bg-slate-50 px-2 py-1.5">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      Evidence
                    </span>
                    {item.evidence.map((ev, i) => (
                      <p key={i} className="mt-1 text-[11px] text-slate-600">
                        {ev.status}: {ev.claim} {ev.evidence ? `-> ${ev.evidence}` : ""}
                      </p>
                    ))}
                  </div>
                )}
                {item.judge_rationale && (
                  <p className="mb-2 rounded border border-slate-100 bg-slate-50 px-2 py-1.5 text-[11px] text-slate-600">
                    Judge: {item.judge_rationale}
                  </p>
                )}
                {item.decision_explanation.length > 0 && (
                  <div className="mb-2 rounded border border-slate-100 bg-slate-50 px-2 py-1.5">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                      Why?
                    </span>
                    {item.decision_explanation.map((line, i) => (
                      <p key={i} className="mt-0.5 text-[11px] text-slate-600">
                        {line}
                      </p>
                    ))}
                  </div>
                )}

                {editing === item.request_id ? (
                  <div className="mb-2">
                    <textarea
                      value={editText}
                      onChange={(e) => setEditText(e.target.value)}
                      className="w-full rounded border border-slate-200 px-2 py-1.5 text-xs text-slate-700 outline-none focus:border-indigo-400"
                      rows={3}
                      placeholder="Enter edited response..."
                    />
                    <div className="mt-1.5 flex gap-2">
                      <button
                        onClick={() => decide(item.request_id, "EDIT")}
                        disabled={busy === item.request_id}
                        className="flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-indigo-700 disabled:opacity-40"
                      >
                        <Check className="h-3 w-3" /> Save Edit
                      </button>
                      <button
                        onClick={() => {
                          setEditing(null);
                          setEditText("");
                        }}
                        className="rounded-md px-2.5 py-1 text-xs text-slate-500 transition hover:bg-slate-100"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex gap-2">
                    <button
                      onClick={() => decide(item.request_id, "APPROVE")}
                      disabled={busy === item.request_id}
                      className="flex items-center gap-1 rounded-md bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-emerald-700 disabled:opacity-40"
                    >
                      <Check className="h-3 w-3" /> Approve
                    </button>
                    <button
                      onClick={() => {
                        setEditing(item.request_id);
                        setEditText(item.original_response);
                      }}
                      disabled={busy === item.request_id}
                      className="flex items-center gap-1 rounded-md bg-amber-600 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-amber-700 disabled:opacity-40"
                    >
                      <Edit3 className="h-3 w-3" /> Edit
                    </button>
                    <button
                      onClick={() => decide(item.request_id, "REJECT")}
                      disabled={busy === item.request_id}
                      className="flex items-center gap-1 rounded-md bg-rose-600 px-2.5 py-1 text-xs font-medium text-white transition hover:bg-rose-700 disabled:opacity-40"
                    >
                      <X className="h-3 w-3" /> Reject
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
