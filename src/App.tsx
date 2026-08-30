import { useCallback, useEffect, useState } from "react";
import { Shield, ScrollText, Inbox, GitCompareArrows } from "lucide-react";
import type {
  AuditEvent,
  PipelineResult,
  ProfileConfig,
  ReviewItem,
  SubmitRequestPayload,
} from "./types";
import type { DemoScenario } from "./scenarios";
import { getAuditLog, getReviewQueue, submitRequest } from "./api";
import { TrafficList } from "./components/TrafficList";
import { RequestDetail } from "./components/RequestDetail";
import { ReviewQueue } from "./components/ReviewQueue";
import { AuditLog } from "./components/AuditLog";
import { RequestInput } from "./components/RequestInput";
import { ProfileComparisonDemo } from "./components/ProfileComparisonDemo";

type Tab = "review" | "audit" | "compare";

export function App() {
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [reviewItems, setReviewItems] = useState<ReviewItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [currentResult, setCurrentResult] = useState<PipelineResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("review");
  const [selectedScenario, setSelectedScenario] = useState<DemoScenario | null>(null);
  const [selectedProfile, setSelectedProfile] = useState<ProfileConfig | null>(null);

  const refreshAudit = useCallback(async () => {
    try {
      const events = await getAuditLog(100);
      setAuditEvents(events);
    } catch (e) {
      console.error("Failed to fetch audit log", e);
    }
  }, []);

  const refreshReview = useCallback(async () => {
    try {
      const items = await getReviewQueue();
      setReviewItems(items);
    } catch (e) {
      console.error("Failed to fetch review queue", e);
    }
  }, []);

  useEffect(() => {
    refreshAudit();
    refreshReview();
  }, [refreshAudit, refreshReview]);

  const handleSubmit = useCallback(
    async (payload: SubmitRequestPayload, secondTurnPrompt?: string) => {
      setLoading(true);
      setError(null);
      setCurrentResult(null);
      try {
        const result = await submitRequest(payload);
        if (secondTurnPrompt && payload.conversation_id) {
          // Multi-turn demo: fire turn 2 reusing the same conversation_id so
          // ControlPlane can check for inherited risk from turn 1. The
          // second result is the interesting one to show -- turn 1 stays
          // visible in the traffic list for context.
          const turn2 = await submitRequest({
            prompt: secondTurnPrompt,
            application: payload.application,
            application_profile: payload.application_profile,
            conversation_id: payload.conversation_id,
            turn_index: 1,
          });
          setCurrentResult(turn2);
          setSelectedId(turn2.request_id);
        } else {
          setCurrentResult(result);
          setSelectedId(result.request_id);
        }
        await refreshAudit();
        await refreshReview();
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to process request");
      } finally {
        setLoading(false);
      }
    },
    [refreshAudit, refreshReview],
  );

  const handleSelect = useCallback(
    (id: string) => {
      setSelectedId(id);
      setCurrentResult(null);
    },
    [],
  );

  const selectedEvent = auditEvents.find((e) => e.request_id === selectedId) ?? null;

  return (
    <div className="flex h-screen flex-col bg-slate-100 text-slate-900">
      {/* Top bar */}
      <header className="flex items-center justify-between border-b border-slate-200 bg-white px-5 py-3 shadow-sm">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 shadow-sm">
            <Shield className="h-4.5 w-4.5 text-white" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-slate-800">
              ControlPlane
            </h1>
            <p className="text-[10px] text-slate-400">
              Real-time AI intervention layer
            </p>
          </div>
        </div>
        <div className="flex items-center gap-4 text-xs text-slate-500">
          <span className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            Adaptive scrutiny
          </span>
          <span className="font-mono text-[11px] text-slate-400">v0.1.0</span>
        </div>
      </header>

      {/* USP banner */}
      <div className="border-b border-slate-200 bg-slate-900 px-5 py-2">
        <p className="text-center text-xs text-slate-300">
          ControlPlane decides what happens to an AI response{" "}
          <span className="font-semibold text-white">before</span> the user receives it.
        </p>
      </div>

      {/* Request input */}
      <RequestInput
        onSubmit={handleSubmit}
        loading={loading}
        selectedScenario={selectedScenario}
        onSelectScenario={setSelectedScenario}
        selectedProfile={selectedProfile}
        onSelectProfile={setSelectedProfile}
      />

      {error && (
        <div className="border-b border-rose-200 bg-rose-50 px-5 py-2">
          <p className="text-xs text-rose-600">{error}</p>
        </div>
      )}

      {/* Main 3-column layout */}
      <div className="flex flex-1 overflow-hidden">
        {/* Left: live traffic */}
        <aside className="w-72 shrink-0 border-r border-slate-200 bg-white">
          <TrafficList
            events={auditEvents}
            selectedId={selectedId}
            onSelect={handleSelect}
            onRefresh={refreshAudit}
            loading={loading}
          />
        </aside>

        {/* Center: request detail */}
        <main className="flex-1 overflow-hidden bg-slate-100">
          <RequestDetail result={currentResult} event={selectedEvent} />
        </main>

        {/* Right: evaluation / intervention panel */}
        <aside className="w-80 shrink-0 border-l border-slate-200 bg-white">
          {/* Tab switcher */}
          <div className="flex border-b border-slate-200">
            <button
              onClick={() => setTab("review")}
              className={`flex flex-1 items-center justify-center gap-1.5 py-2.5 text-xs font-medium transition ${
                tab === "review"
                  ? "border-b-2 border-indigo-500 text-indigo-600"
                  : "text-slate-500 hover:text-slate-700"
              }`}
            >
              <Inbox className="h-3.5 w-3.5" />
              Review Queue
              {reviewItems.length > 0 && (
                <span className="rounded-full bg-orange-100 px-1.5 text-[9px] font-bold text-orange-600">
                  {reviewItems.length}
                </span>
              )}
            </button>
            <button
              onClick={() => setTab("audit")}
              className={`flex flex-1 items-center justify-center gap-1.5 py-2.5 text-xs font-medium transition ${
                tab === "audit"
                  ? "border-b-2 border-indigo-500 text-indigo-600"
                  : "text-slate-500 hover:text-slate-700"
              }`}
            >
              <ScrollText className="h-3.5 w-3.5" />
              Audit Log
            </button>
            <button
              onClick={() => setTab("compare")}
              className={`flex flex-1 items-center justify-center gap-1.5 py-2.5 text-xs font-medium transition ${
                tab === "compare"
                  ? "border-b-2 border-indigo-500 text-indigo-600"
                  : "text-slate-500 hover:text-slate-700"
              }`}
              title="Same AI response, different application profiles"
            >
              <GitCompareArrows className="h-3.5 w-3.5" />
              Compare
            </button>
          </div>
          <div className="h-[calc(100%-41px)] overflow-y-auto">
            {tab === "review" ? (
              <ReviewQueue
                items={reviewItems}
                onDecided={() => {
                  refreshAudit();
                  refreshReview();
                }}
              />
            ) : tab === "audit" ? (
              <AuditLog events={auditEvents} />
            ) : (
              <div className="p-3">
                <ProfileComparisonDemo />
              </div>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}

export default App;
