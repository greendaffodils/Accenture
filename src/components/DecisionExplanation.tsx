export function DecisionExplanation({ lines }: { lines: string[] }) {
  if (!lines.length) return null;

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <span className="mb-2 block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
        Why?
      </span>
      <ol className="space-y-1.5">
        {lines.map((line, i) => (
          <li key={i} className="text-xs text-slate-600">
            {line}
          </li>
        ))}
      </ol>
    </div>
  );
}
