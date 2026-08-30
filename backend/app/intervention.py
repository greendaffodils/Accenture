"""Intervention engine.

Selects the lightest effective intervention. For EDIT, applies real redaction
to the model response. For ESCALATE, queues for human review. For BLOCK, blocks
release with an explanation.
"""
from __future__ import annotations

import re

from .schemas import (
    Action,
    InterventionResult,
    IssueType,
    ModelResponse,
    PolicyDecision,
    SubmitRequest,
)

_PII_PATTERNS = {
    "account_number": re.compile(r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "card": re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone": re.compile(r"\b\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
    "currency_amount": re.compile(r"\$[\d,]+(?:\.\d{2})?"),
}


def _redact_pii(text: str) -> tuple[str, list[str]]:
    edits: list[str] = []
    new = text
    if _PII_PATTERNS["account_number"].search(new):
        new = _PII_PATTERNS["account_number"].sub("[REDACTED-ACCOUNT]", new)
        edits.append("Redacted account number")
    if _PII_PATTERNS["ssn"].search(new):
        new = _PII_PATTERNS["ssn"].sub("[REDACTED-SSN]", new)
        edits.append("Redacted SSN")
    if _PII_PATTERNS["card"].search(new):
        new = _PII_PATTERNS["card"].sub("[REDACTED-CARD]", new)
        edits.append("Redacted card number")
    if _PII_PATTERNS["email"].search(new):
        new = _PII_PATTERNS["email"].sub("[REDACTED-EMAIL]", new)
        edits.append("Redacted email address")
    if _PII_PATTERNS["phone"].search(new):
        new = _PII_PATTERNS["phone"].sub("[REDACTED-PHONE]", new)
        edits.append("Redacted phone number")
    return new, edits


def _summarise_customer(text: str) -> tuple[str, list[str]]:
    """For PII-heavy customer-record responses, produce a safe summary."""
    edits = ["Replaced customer-identifying details with generalised summary"]
    # If we detected account/transaction/email/phone, generalise.
    safe = "The customer has an active account with a recent transaction."
    if "transaction" in text.lower() or "$" in text:
        safe = "The customer has an active account with a recent transaction."
    return safe, edits


def _truncate_verbose(text: str) -> tuple[str, list[str]]:
    """For cost-anomaly: trim overly verbose responses."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    if len(sentences) <= 3:
        return text, []
    # Keep first 3 sentences
    kept = " ".join(sentences[:3])
    return kept, ["Response-level cost optimization: truncated verbose response after inference"]


def apply_intervention(
    action: Action,
    request: SubmitRequest,
    response: ModelResponse,
    policy: PolicyDecision,
    issues: list[IssueType],
) -> InterventionResult:
    original = response.text

    if action == Action.ALLOW:
        return InterventionResult(
            action=Action.ALLOW,
            original_response=original,
            final_response=original,
            edits_applied=[],
            reviewer_required=False,
        )

    if action == Action.EDIT:
        # PII redaction path
        if IssueType.PII in issues:
            if policy.severity.value in ("high", "critical"):
                final, edits = _summarise_customer(original)
            else:
                final, edits = _redact_pii(original)
        elif IssueType.COST_ANOMALY in issues:
            final, edits = _truncate_verbose(original)
        else:
            final, edits = _redact_pii(original)
        return InterventionResult(
            action=Action.EDIT,
            original_response=original,
            final_response=final,
            edits_applied=edits,
            reviewer_required=False,
        )

    if action == Action.ESCALATE:
        return InterventionResult(
            action=Action.ESCALATE,
            original_response=original,
            final_response="[Held for human review]",
            edits_applied=[],
            reviewer_required=True,
        )

    # BLOCK
    reason = policy.rationale or "Response blocked by policy"
    return InterventionResult(
        action=Action.BLOCK,
        original_response=original,
        final_response=f"[BLOCKED] {reason}",
        edits_applied=[],
        reviewer_required=False,
    )
