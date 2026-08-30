"""Lightweight multi-turn risk propagation.

This is intentionally NOT a full conversation/agent framework -- just enough
state to demonstrate that ControlPlane protects against compounding
downstream risk, not only isolated single-turn responses. Each turn records
its own *intrinsic* (pre-inheritance) signal, so a long conversation doesn't
spiral into an inevitable BLOCK purely from carrying risk forward turn over
turn -- each later turn only inherits the single worst prior signal, not an
accumulated sum.
"""
from __future__ import annotations

from threading import Lock
from typing import Optional

from pydantic import BaseModel

from .schemas import Severity

# A CONTRADICTED claim is a stronger signal than a merely-unverifiable one --
# INSUFFICIENT_EVIDENCE means "we couldn't confirm this", not "this is wrong".
_GROUNDING_SEVERITY: dict[str, Severity] = {
    "CONTRADICTED": Severity.HIGH,
    "INSUFFICIENT_EVIDENCE": Severity.MEDIUM,
}
_RISK_LEVEL_SEVERITY: dict[str, Severity] = {
    "CRITICAL": Severity.HIGH,
    "HIGH": Severity.MEDIUM,
}
_SEVERITY_RANK = {Severity.NONE: 0, Severity.LOW: 1, Severity.MEDIUM: 2, Severity.HIGH: 3, Severity.CRITICAL: 4}


class TurnRecord(BaseModel):
    conversation_id: str
    turn_index: int
    request_id: str
    risk_level: str  # matches UnifiedRiskScore.level: LOW/MEDIUM/HIGH/CRITICAL
    grounding_statuses: list[str] = []

    def inherited_severity(self) -> Optional[Severity]:
        """The severity a later turn should inherit from this one, or None
        if this turn wasn't risky enough to carry forward. Takes the worst
        of (a) this turn's overall risk band and (b) any risky grounding
        status on an individual claim -- either alone can justify carrying
        risk forward, even if the other looks unremarkable."""
        candidates = [_RISK_LEVEL_SEVERITY.get(self.risk_level)]
        candidates += [_GROUNDING_SEVERITY.get(s) for s in self.grounding_statuses]
        found = [c for c in candidates if c is not None]
        if not found:
            return None
        return max(found, key=lambda s: _SEVERITY_RANK[s])


class ConversationStore:
    def __init__(self) -> None:
        self._turns: dict[str, list[TurnRecord]] = {}
        self._lock = Lock()

    def record_turn(self, record: TurnRecord) -> None:
        with self._lock:
            self._turns.setdefault(record.conversation_id, []).append(record)

    def prior_signal(self, conversation_id: Optional[str]) -> Optional[TurnRecord]:
        """Return the worst prior turn in this conversation that carries an
        inheritable risk signal, or None if there isn't one."""
        if not conversation_id:
            return None
        with self._lock:
            turns = list(self._turns.get(conversation_id, []))
        risky = [t for t in turns if t.inherited_severity() is not None]
        if not risky:
            return None
        risky.sort(key=lambda t: (_SEVERITY_RANK[t.inherited_severity()], t.turn_index), reverse=True)
        return risky[0]


conversation_store = ConversationStore()
