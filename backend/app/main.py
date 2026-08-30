"""FastAPI app exposing the ControlPlane API."""
from __future__ import annotations

import os
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .audit import audit_logger
from .feedback import compute_review_metrics
from .pipeline import run_pipeline
from .profiles import PROFILE_TABLE
from .review_queue import review_queue
from .schemas import ReviewDecision, SubmitRequest

app = FastAPI(title="ControlPlane API", version="0.1.0")

# Allow the Vite dev server (and any local origin) to call the API.
_allowed_origin = os.getenv("CORS_ORIGIN", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[_allowed_origin] if _allowed_origin != "*" else ["*"],
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "model_provider": os.getenv("MODEL_PROVIDER", "mock")}


@app.post("/api/request", response_model=None)
def submit_request(req: SubmitRequest):
    """Submit a request through the ControlPlane pipeline."""
    try:
        result = run_pipeline(req)
        return result
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Pipeline error: {exc}") from exc


@app.get("/api/audit")
def get_audit(limit: int = 50):
    return audit_logger.recent(limit)


@app.get("/api/audit/{request_id}")
def get_audit_event(request_id: str):
    event = audit_logger.get(request_id)
    if not event:
        raise HTTPException(status_code=404, detail="Audit event not found")
    return event


@app.get("/api/review")
def get_review_queue():
    return review_queue.all_items()


@app.get("/api/profiles")
def get_profiles():
    """Application risk profiles available to the frontend's profile
    selector. The backend is the sole source of truth -- the frontend never
    hardcodes profile metadata."""
    return list(PROFILE_TABLE.values())


@app.get("/api/metrics/review")
def get_review_metrics():
    return compute_review_metrics()


@app.post("/api/review/decide")
def submit_review_decision(decision: ReviewDecision):
    """Human reviewer approves / rejects / edits an escalated request."""
    item = review_queue.get(decision.request_id)
    if not item:
        raise HTTPException(status_code=404, detail="Review item not found")
    review_queue.remove(decision.request_id)
    audit_logger.update_reviewer_decision(
        decision.request_id, decision.decision, decision.edited_response
    )
    return {"status": "ok", "request_id": decision.request_id, "decision": decision.decision}
