"""Human review feedback loop metrics.

These are prototype/proxy metrics for tuning policies over time, not
statistically validated accuracy figures -- see ReviewMetrics.note.

Important limitation, stated explicitly rather than glossed over: the review
queue only ever contains ESCALATEd items. An ALLOW/EDIT/BLOCK response that
was actually wrong never reaches a human reviewer, so a true false-negative
rate is not computable from this data source alone. We do not fabricate one.
"""
from __future__ import annotations

from .audit import audit_logger
from .schemas import Action, ReviewMetrics


def compute_review_metrics() -> ReviewMetrics:
    events = [e for e in audit_logger.all_events() if e.reviewer_decision is not None]

    approvals = sum(1 for e in events if e.reviewer_decision == "APPROVE")
    rejections = sum(1 for e in events if e.reviewer_decision == "REJECT")
    edits = sum(1 for e in events if e.reviewer_decision == "EDIT")
    total = len(events)
    override_count = rejections + edits
    override_rate = round(override_count / total, 4) if total else 0.0

    # A false-positive *candidate*: ControlPlane recommended ESCALATE (i.e.
    # flagged the response as needing human review), and the human decided
    # it was fine as-is (APPROVE). Labelled a "candidate" deliberately -- an
    # approval doesn't prove the original response was safe, only that this
    # reviewer didn't object to it.
    false_positive_candidates = sum(
        1 for e in events if e.action == Action.ESCALATE and e.reviewer_decision == "APPROVE"
    )
    fp_rate = round(false_positive_candidates / total, 4) if total else 0.0

    by_profile: dict[str, int] = {}
    for e in events:
        key = e.application_profile or "none"
        by_profile[key] = by_profile.get(key, 0) + 1

    return ReviewMetrics(
        total_reviewed=total,
        approvals=approvals,
        rejections=rejections,
        edits=edits,
        override_count=override_count,
        override_rate=override_rate,
        false_positive_candidates=false_positive_candidates,
        false_positive_candidate_rate=fp_rate,
        by_profile=by_profile,
    )
