import { useState } from "react";
import { Send, Loader2, ChevronDown } from "lucide-react";
import { DEMO_SCENARIOS, type DemoScenario } from "../scenarios";
import type { ProfileConfig, SubmitRequestPayload } from "../types";
import { ProfileSelector } from "./ProfileSelector";

interface Props {
  onSubmit: (payload: SubmitRequestPayload, secondTurnPrompt?: string) => void;
  loading: boolean;
  selectedScenario: DemoScenario | null;
  onSelectScenario: (s: DemoScenario | null) => void;
  selectedProfile: ProfileConfig | null;
  onSelectProfile: (p: ProfileConfig | null) => void;
}

export function RequestInput({
  onSubmit,
  loading,
  selectedScenario,
  onSelectScenario,
  selectedProfile,
  onSelectProfile,
}: Props) {
  const [prompt, setPrompt] = useState("");
  const [context, setContext] = useState("");
  const [showContext, setShowContext] = useState(false);
  const [app, setApp] = useState("web-app");
  const [maxTokens, setMaxTokens] = useState(512);

  function applyScenario(s: DemoScenario) {
    onSelectScenario(s);
    setPrompt(s.prompt);
    setContext(s.context ?? "");
    setShowContext(!!s.context);
    setApp(s.application);
    setMaxTokens(s.expected_max_tokens ?? 512);
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!prompt.trim() || loading) return;
    const isMultiTurn = !!selectedScenario?.secondTurnPrompt;
    const payload: SubmitRequestPayload = {
      prompt: prompt.trim(),
      application: app.trim() || "web-app",
      context: context.trim() || undefined,
      expected_max_tokens: maxTokens,
      application_profile: selectedProfile?.id,
      conversation_id: isMultiTurn ? `multi-turn-${Date.now()}` : undefined,
      turn_index: isMultiTurn ? 0 : undefined,
    };
    onSubmit(payload, selectedScenario?.secondTurnPrompt);
  }

  return (
    <div className="border-b border-slate-200 bg-white px-5 py-4">
      {/* Demo scenario chips */}
      <div className="mb-3">
        <span className="mb-1.5 block text-[10px] font-semibold uppercase tracking-wider text-slate-500">
          Demo Scenarios
        </span>
        <div className="flex flex-wrap gap-2">
          {DEMO_SCENARIOS.map((s) => (
            <button
              key={s.id}
              onClick={() => applyScenario(s)}
              className={`rounded-md border px-2.5 py-1 text-xs font-medium transition ${
                selectedScenario?.id === s.id
                  ? "border-indigo-500 bg-indigo-50 text-indigo-700"
                  : "border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50"
              }`}
            >
              {s.title}
            </button>
          ))}
        </div>
        {selectedScenario && (
          <p className="mt-1.5 text-[11px] text-slate-500">{selectedScenario.description}</p>
        )}
      </div>

      <form onSubmit={handleSubmit} className="space-y-3">
        <div>
          <label className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Request to AI Model
          </label>
          <textarea
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            disabled={loading}
            rows={2}
            className="w-full resize-none rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700 outline-none transition focus:border-indigo-400 focus:ring-1 focus:ring-indigo-100 disabled:bg-slate-50"
            placeholder="Enter a prompt to send through ControlPlane..."
          />
        </div>

        <div className="flex items-center gap-3">
          <div className="flex-1">
            <input
              type="text"
              value={app}
              onChange={(e) => setApp(e.target.value)}
              disabled={loading}
              className="w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-700 outline-none focus:border-indigo-400 disabled:bg-slate-50"
              placeholder="application name"
            />
          </div>
          <ProfileSelector selectedProfileId={selectedProfile?.id ?? null} onSelect={onSelectProfile} />
          <div className="w-28">
            <input
              type="number"
              value={maxTokens}
              onChange={(e) => setMaxTokens(Number(e.target.value) || 512)}
              disabled={loading}
              min={1}
              max={32000}
              className="w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-700 outline-none focus:border-indigo-400 disabled:bg-slate-50"
              placeholder="max tokens"
            />
          </div>
          <button
            type="button"
            onClick={() => setShowContext(!showContext)}
            className="flex items-center gap-1 text-xs text-slate-500 transition hover:text-slate-700"
          >
            <ChevronDown
              className={`h-3 w-3 transition-transform ${showContext ? "rotate-180" : ""}`}
            />
            Context
          </button>
          <button
            type="submit"
            disabled={loading || !prompt.trim()}
            className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white shadow-sm transition hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
            {loading ? "Processing" : "Send"}
          </button>
        </div>

        {showContext && (
          <div>
            <label className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              Trusted Context (for grounding checks)
            </label>
            <textarea
              value={context}
              onChange={(e) => setContext(e.target.value)}
              disabled={loading}
              rows={2}
              className="w-full resize-none rounded-lg border border-slate-200 px-3 py-2 text-xs text-slate-700 outline-none focus:border-indigo-400 disabled:bg-slate-50"
              placeholder="Supply trusted facts the model should be grounded in..."
            />
          </div>
        )}
      </form>
    </div>
  );
}
