import type { ActionType, SeverityType } from "./types";

export function actionColor(action: ActionType): string {
  switch (action) {
    case "ALLOW":
      return "text-emerald-600 bg-emerald-50 border-emerald-200";
    case "EDIT":
      return "text-amber-600 bg-amber-50 border-amber-200";
    case "ESCALATE":
      return "text-orange-600 bg-orange-50 border-orange-200";
    case "BLOCK":
      return "text-rose-600 bg-rose-50 border-rose-200";
  }
}

export function actionDot(action: ActionType): string {
  switch (action) {
    case "ALLOW":
      return "bg-emerald-500";
    case "EDIT":
      return "bg-amber-500";
    case "ESCALATE":
      return "bg-orange-500";
    case "BLOCK":
      return "bg-rose-500";
  }
}

export function severityColor(severity: SeverityType): string {
  switch (severity) {
    case "none":
      return "text-slate-400";
    case "low":
      return "text-slate-500";
    case "medium":
      return "text-amber-600";
    case "high":
      return "text-orange-600";
    case "critical":
      return "text-rose-600";
  }
}

export function riskColor(score: number): string {
  if (score >= 0.7) return "text-rose-600";
  if (score >= 0.4) return "text-amber-600";
  if (score > 0) return "text-slate-600";
  return "text-emerald-600";
}

export function riskBg(score: number): string {
  if (score >= 0.7) return "bg-rose-500";
  if (score >= 0.4) return "bg-amber-500";
  if (score > 0) return "bg-slate-400";
  return "bg-emerald-500";
}

export function formatTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleTimeString("en-US", {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function formatCost(usd: number): string {
  if (usd < 0.001) return `$${usd.toFixed(6)}`;
  return `$${usd.toFixed(4)}`;
}
