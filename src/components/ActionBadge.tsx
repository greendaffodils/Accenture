import type { ActionType } from "../types";
import { actionColor, actionDot } from "../utils";

interface Props {
  action: ActionType;
  size?: "sm" | "md";
}

export function ActionBadge({ action, size = "md" }: Props) {
  const padding = size === "sm" ? "px-2 py-0.5 text-[10px]" : "px-2.5 py-1 text-xs";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border font-semibold uppercase tracking-wide ${padding} ${actionColor(action)}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${actionDot(action)}`} />
      {action}
    </span>
  );
}
