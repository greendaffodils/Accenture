"""Audit logger -- in-memory ring buffer of structured intervention events.

In production this would persist to a durable store; for the prototype we keep
an in-memory list exposed via the API.
"""
from __future__ import annotations

from collections import deque
from threading import Lock
from typing import Optional

from .schemas import AuditEvent

_MAX_EVENTS = 500


class AuditLogger:
    def __init__(self, max_events: int = _MAX_EVENTS) -> None:
        self._events: deque[AuditEvent] = deque(maxlen=max_events)
        self._lock = Lock()

    def record(self, event: AuditEvent) -> None:
        with self._lock:
            self._events.append(event)

    def all_events(self) -> list[AuditEvent]:
        with self._lock:
            return list(self._events)

    def recent(self, limit: int = 50) -> list[AuditEvent]:
        with self._lock:
            return list(self._events)[-limit:]

    def get(self, request_id: str) -> Optional[AuditEvent]:
        with self._lock:
            for e in reversed(self._events):
                if e.request_id == request_id:
                    return e
        return None

    def update_reviewer_decision(
        self, request_id: str, decision: str, edited_response: str | None = None
    ) -> bool:
        with self._lock:
            for e in reversed(self._events):
                if e.request_id == request_id:
                    e.reviewer_decision = decision
                    if decision == "APPROVE":
                        e.final_response = e.original_response
                    elif decision == "REJECT":
                        e.final_response = "[REJECTED BY HUMAN REVIEW]"
                    elif decision == "EDIT" and edited_response is not None:
                        e.reviewer_edited_response = edited_response
                        e.final_response = edited_response
                    return True
        return False


audit_logger = AuditLogger()
