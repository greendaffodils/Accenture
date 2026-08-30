import type {
  AuditEvent,
  PipelineResult,
  ProfileConfig,
  ReviewItem,
  ReviewMetrics,
  SubmitRequestPayload,
} from "./types";

const API_BASE = "http://localhost:8001/api";

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`API error ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export async function submitRequest(
  payload: SubmitRequestPayload,
): Promise<PipelineResult> {
  const res = await fetch(`${API_BASE}/request`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<PipelineResult>(res);
}

export async function getAuditLog(limit = 50): Promise<AuditEvent[]> {
  const res = await fetch(`${API_BASE}/audit?limit=${limit}`);
  return handleResponse<AuditEvent[]>(res);
}

export async function getReviewQueue(): Promise<ReviewItem[]> {
  const res = await fetch(`${API_BASE}/review`);
  return handleResponse<ReviewItem[]>(res);
}

export async function getProfiles(): Promise<ProfileConfig[]> {
  const res = await fetch(`${API_BASE}/profiles`);
  return handleResponse<ProfileConfig[]>(res);
}

export async function getReviewMetrics(): Promise<ReviewMetrics> {
  const res = await fetch(`${API_BASE}/metrics/review`);
  return handleResponse<ReviewMetrics>(res);
}

export async function submitReviewDecision(
  requestId: string,
  decision: string,
  editedResponse?: string,
): Promise<{ status: string; request_id: string; decision: string }> {
  const res = await fetch(`${API_BASE}/review/decide`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      request_id: requestId,
      decision,
      edited_response: editedResponse ?? null,
    }),
  });
  return handleResponse<{ status: string; request_id: string; decision: string }>(res);
}
