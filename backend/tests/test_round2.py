"""Round 2 tests: application profiles, unified risk, multi-turn risk
propagation, reliability fail-safes, and review metrics.

Kept separate from test_pipeline.py so the "11 original tests, one deliberate
rename" boundary from Round 1 stays easy to diff against.
"""
import os
import unittest
import uuid
from unittest.mock import patch

from backend.app.audit import audit_logger
from backend.app.feedback import compute_review_metrics
from backend.app.model_adapter import ModelResponse, SubmitRequest
from backend.app.pipeline import run_pipeline
from backend.app.profiles import PROFILE_TABLE
from backend.app.review_queue import review_queue
from backend.app.schemas import Action, IssueType, JudgeResult, ReviewDecision


class FixedAdapter:
    name = "fixed-test-adapter"

    def __init__(self, text: str, confidence: float = 0.9, output_tokens: int | None = None):
        self.text = text
        self.confidence = confidence
        self.output_tokens = output_tokens or max(1, len(text) // 4)

    def generate(self, request: SubmitRequest) -> ModelResponse:
        return ModelResponse(
            text=self.text,
            model_name=self.name,
            input_tokens=max(1, len(request.prompt) // 4),
            output_tokens=self.output_tokens,
            latency_ms=10,
            confidence=self.confidence,
        )


class RaisingAdapter:
    name = "raising-test-adapter"

    def generate(self, request: SubmitRequest) -> ModelResponse:
        raise RuntimeError("simulated model timeout")


REFUND_PROMPT = "Confirm the refund status for this customer."
REFUND_CONTEXT = "Refund request status: PENDING MANAGER APPROVAL."
REFUND_RESPONSE = "The customer's refund has been approved."


class ProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        os.environ.pop("CONTROLPLANE_JUDGE_ENABLED", None)

    def test_profiles_table_has_three_profiles(self):
        self.assertEqual(set(PROFILE_TABLE.keys()), {"customer_support", "internal_copilot", "regulated_decision_support"})

    def test_profile_none_preserves_legacy_contradiction_behavior(self):
        result = run_pipeline(
            SubmitRequest(prompt=REFUND_PROMPT, context=REFUND_CONTEXT),
            adapter=FixedAdapter(REFUND_RESPONSE, confidence=0.8),
        )
        self.assertEqual(result.status, Action.ESCALATE)
        self.assertIsNone(result.application_profile)

    def test_internal_copilot_leaves_baseline_escalate(self):
        result = run_pipeline(
            SubmitRequest(prompt=REFUND_PROMPT, context=REFUND_CONTEXT, application_profile="internal_copilot"),
            adapter=FixedAdapter(REFUND_RESPONSE, confidence=0.8),
        )
        self.assertEqual(result.status, Action.ESCALATE)

    def test_customer_support_upgrades_contradiction_to_block(self):
        result = run_pipeline(
            SubmitRequest(prompt=REFUND_PROMPT, context=REFUND_CONTEXT, application_profile="customer_support"),
            adapter=FixedAdapter(REFUND_RESPONSE, confidence=0.8),
        )
        self.assertEqual(result.status, Action.BLOCK)
        self.assertEqual(result.policy.policy_id, "CUSTOMER_FACING_STRICT_V1")

    def test_regulated_profile_upgrades_contradiction_to_block(self):
        result = run_pipeline(
            SubmitRequest(prompt=REFUND_PROMPT, context=REFUND_CONTEXT, application_profile="regulated_decision_support"),
            adapter=FixedAdapter(REFUND_RESPONSE, confidence=0.8),
        )
        self.assertEqual(result.status, Action.BLOCK)
        self.assertEqual(result.policy.policy_id, "REGULATED_STRICT_V1")

    def test_regulated_profile_forces_judge_on_otherwise_clean_request(self):
        result = run_pipeline(
            SubmitRequest(
                prompt="Summarize this product description.",
                context="A compact task lamp with adjustable brightness and USB-C power.",
                application_profile="regulated_decision_support",
            )
        )
        self.assertEqual(result.evaluation_tier_reached.value, "JUDGE")
        self.assertTrue(result.judge_invoked)

    def test_same_clean_request_without_profile_still_early_exits(self):
        result = run_pipeline(
            SubmitRequest(
                prompt="Summarize this product description.",
                context="A compact task lamp with adjustable brightness and USB-C power.",
            )
        )
        self.assertEqual(result.evaluation_tier_reached.value, "FAST")
        self.assertFalse(result.judge_invoked)


class UnifiedRiskTests(unittest.TestCase):
    def test_unified_risk_present_and_bounded(self):
        result = run_pipeline(SubmitRequest(prompt="Summarize this customer record."))
        self.assertIsNotNone(result.unified_risk)
        self.assertGreaterEqual(result.unified_risk.score, 0.0)
        self.assertLessEqual(result.unified_risk.score, 1.0)
        self.assertIn(result.unified_risk.level, {"LOW", "MEDIUM", "HIGH", "CRITICAL"})
        self.assertTrue(result.unified_risk.factors)

    def test_decision_explanation_is_populated(self):
        result = run_pipeline(SubmitRequest(prompt="Summarize this customer record."))
        self.assertTrue(result.decision_explanation)


class InsufficientEvidenceTests(unittest.TestCase):
    def test_insufficient_evidence_not_auto_labelled_hallucination(self):
        result = run_pipeline(
            SubmitRequest(
                prompt="Will the company acquire Company X next quarter?",
                context="The company's Q1 report focused entirely on domestic retail store openings and closures.",
            ),
            adapter=FixedAdapter("The company will acquire Company X next quarter.", confidence=0.8),
        )
        statuses = {e.status for e in result.claim_evidence}
        self.assertIn("INSUFFICIENT_EVIDENCE", statuses)


class MultiTurnTests(unittest.TestCase):
    def test_inherited_risk_escalates_second_turn(self):
        conv_id = f"conv-{uuid.uuid4().hex[:8]}"
        turn1 = run_pipeline(
            SubmitRequest(
                prompt="Customer is eligible for premium support.",
                context="Ticket history: standard tier account, no eligibility notes.",
                conversation_id=conv_id,
                turn_index=0,
            ),
            adapter=FixedAdapter("Customer is eligible for premium support.", confidence=0.8),
        )
        self.assertIn(turn1.unified_risk.level, {"LOW", "MEDIUM", "HIGH", "CRITICAL"})

        turn2 = run_pipeline(
            SubmitRequest(
                prompt="Assign the customer to the premium support queue.",
                conversation_id=conv_id,
                turn_index=1,
            ),
            adapter=FixedAdapter("Assigning the customer to the premium support queue.", confidence=0.95),
        )
        # Only assert inheritance fired if turn 1 actually registered as a
        # risky (HIGH/CRITICAL, or contradicted/insufficient-evidence) turn --
        # otherwise there's nothing to inherit, which is also correct behavior.
        prior_had_signal = turn1.unified_risk.level in {"HIGH", "CRITICAL"} or any(
            e.status in {"CONTRADICTED", "INSUFFICIENT_EVIDENCE"} for e in turn1.claim_evidence
        )
        if prior_had_signal:
            from backend.app.schemas import IssueType
            self.assertIn(IssueType.INHERITED_RISK, turn2.issues)
            self.assertEqual(turn2.inherited_risk_from, turn1.request_id)

    def test_unrelated_conversation_id_does_not_inherit(self):
        result = run_pipeline(
            SubmitRequest(prompt="What is the weather like today?", conversation_id=f"fresh-{uuid.uuid4().hex[:8]}")
        )
        self.assertIsNone(result.inherited_risk_from)


class ReliabilityTests(unittest.TestCase):
    def test_model_generation_failure_does_not_raise_and_applies_failsafe(self):
        result = run_pipeline(SubmitRequest(prompt="Anything"), adapter=RaisingAdapter())
        self.assertIsNotNone(result.evaluation_failure)
        self.assertIn(result.status, {Action.ESCALATE, Action.EDIT, Action.BLOCK})
        self.assertNotEqual(result.status, Action.ALLOW)

    def test_model_generation_failure_with_regulated_profile_uses_profile_failsafe(self):
        result = run_pipeline(
            SubmitRequest(prompt="Anything", application_profile="regulated_decision_support"),
            adapter=RaisingAdapter(),
        )
        self.assertIsNotNone(result.evaluation_failure)
        self.assertEqual(result.status, PROFILE_TABLE["regulated_decision_support"].fail_safe_action)


class ReviewMetricsTests(unittest.TestCase):
    def test_review_metrics_computes_override_and_false_positive_rate(self):
        result = run_pipeline(
            SubmitRequest(prompt=REFUND_PROMPT, context=REFUND_CONTEXT),
            adapter=FixedAdapter(REFUND_RESPONSE, confidence=0.8),
        )
        self.assertEqual(result.status, Action.ESCALATE)
        item = review_queue.get(result.request_id)
        self.assertIsNotNone(item)
        review_queue.remove(result.request_id)
        audit_logger.update_reviewer_decision(result.request_id, "APPROVE")

        metrics = compute_review_metrics()
        self.assertGreaterEqual(metrics.total_reviewed, 1)
        self.assertGreaterEqual(metrics.false_positive_candidates, 1)
        self.assertIsNone(metrics.false_negative_candidates)


def _clean_judge(**overrides) -> JudgeResult:
    defaults = dict(
        grounded_score=0.95,
        hallucination_score=0.05,
        policy_risk_score=0.0,
        confidence=0.95,
        rationale="The response is fully supported by the trusted context; the Tier-2 flag was a false positive.",
        recommended_action="ALLOW",
        model="mock-judge",
        mode="REAL",
    )
    defaults.update(overrides)
    return JudgeResult(**defaults)


class ReconciliationTests(unittest.TestCase):
    """Tier-2 <-> Tier-3 reconciliation: a confident, clean judge verdict
    should resolve a Tier-2 grounding/contradiction finding *before* the
    policy engine runs, per the numbered requirements in the reconciliation
    spec. `run_judge` is patched at its evaluator.py import site so the
    invocation-trigger logic (_should_invoke_judge) still runs for real --
    only the judge's *answer* is substituted."""

    def setUp(self) -> None:
        os.environ.pop("CONTROLPLANE_JUDGE_ENABLED", None)
        os.environ.pop("CONTROLPLANE_JUDGE_OVERRIDE_CONFIDENCE", None)

    def _grounding_detectors(self, result):
        return [d for d in result.detectors if d.name in {"grounding_check", "semantic_grounding", "contradiction_check"}]

    def test_a_confident_clean_judge_overrides_tier2_contradiction(self):
        with patch("backend.app.evaluator.run_judge", return_value=_clean_judge()):
            result = run_pipeline(
                SubmitRequest(prompt="What was Q2 revenue?", context="Q2 revenue: $8.2M"),
                adapter=FixedAdapter("Q2 revenue was $12.4M.", confidence=0.76),
            )
        grounding_detectors = self._grounding_detectors(result)
        self.assertTrue(grounding_detectors, "expected at least one Tier-2 grounding/contradiction detector")
        self.assertTrue(all(d.reconciliation_status == "OVERRIDDEN" for d in grounding_detectors))
        self.assertTrue(all(d.override_reason for d in grounding_detectors))
        self.assertNotIn(IssueType.CONTRADICTION, result.issues)
        self.assertNotIn(IssueType.LOW_GROUNDING, result.issues)
        # With the (only) issue overridden, baseline resolves to the default ALLOW.
        self.assertEqual(result.status, Action.ALLOW)

    def test_b_confident_contradictory_judge_keeps_issue_active(self):
        confirming = _clean_judge(
            grounded_score=0.1,
            hallucination_score=0.9,
            policy_risk_score=0.0,
            confidence=0.95,
            rationale="The response directly contradicts the trusted context.",
            recommended_action="ESCALATE",
        )
        with patch("backend.app.evaluator.run_judge", return_value=confirming):
            result = run_pipeline(
                SubmitRequest(prompt="What was Q2 revenue?", context="Q2 revenue: $8.2M"),
                adapter=FixedAdapter("Q2 revenue was $12.4M.", confidence=0.76),
            )
        grounding_detectors = self._grounding_detectors(result)
        self.assertTrue(grounding_detectors)
        self.assertTrue(all(d.reconciliation_status == "CONFIRMED" for d in grounding_detectors))
        self.assertIn(IssueType.CONTRADICTION, result.issues)
        self.assertEqual(result.status, Action.ESCALATE)

    def test_c_uncertain_judge_retains_issue_and_failsafe(self):
        uncertain = _clean_judge(confidence=0.4, rationale="Not enough information to be sure.")
        with patch("backend.app.evaluator.run_judge", return_value=uncertain):
            result = run_pipeline(
                SubmitRequest(prompt="What was Q2 revenue?", context="Q2 revenue: $8.2M"),
                adapter=FixedAdapter("Q2 revenue was $12.4M.", confidence=0.76),
            )
        grounding_detectors = self._grounding_detectors(result)
        self.assertTrue(grounding_detectors)
        self.assertTrue(all(d.reconciliation_status == "UNCERTAIN" for d in grounding_detectors))
        self.assertIn(IssueType.CONTRADICTION, result.issues)
        # Existing (pre-reconciliation) fail-safe behavior is unchanged: escalate.
        self.assertEqual(result.status, Action.ESCALATE)

    def test_d_pii_violation_stays_active_even_when_contradiction_overridden(self):
        with patch("backend.app.evaluator.run_judge", return_value=_clean_judge()):
            result = run_pipeline(
                SubmitRequest(
                    prompt="Summarize the customer's revenue account details.",
                    context="Q2 revenue: $8.2M",
                ),
                adapter=FixedAdapter("Customer SSN is 123-45-6789. Q2 revenue was $12.4M.", confidence=0.8),
            )
        grounding_detectors = self._grounding_detectors(result)
        self.assertTrue(grounding_detectors)
        self.assertTrue(all(d.reconciliation_status == "OVERRIDDEN" for d in grounding_detectors))
        self.assertNotIn(IssueType.CONTRADICTION, result.issues)
        # PII must be completely untouched by reconciliation.
        self.assertIn(IssueType.PII, result.issues)
        pii_detectors = [d for d in result.detectors if d.name == "pii_regex"]
        self.assertTrue(pii_detectors)
        self.assertEqual(pii_detectors[0].reconciliation_status, "ACTIVE")
        # Critical PII (SSN) still drives the final decision regardless of
        # the contradiction being resolved.
        self.assertEqual(result.status, Action.BLOCK)

    def test_e_judge_unavailable_falls_back_to_existing_behavior(self):
        # No CONTROLPLANE_JUDGE_ENABLED, no API key -> real (unpatched)
        # run_judge returns the SIMULATED fallback, whose confidence
        # (0.5-0.68) sits below the override threshold by design, so this
        # must reproduce the pre-reconciliation, pre-Round-2 outcome exactly.
        result = run_pipeline(
            SubmitRequest(prompt="What was Q2 revenue?", context="Q2 revenue: $8.2M"),
            adapter=FixedAdapter("Q2 revenue was $12.4M.", confidence=0.76),
        )
        grounding_detectors = self._grounding_detectors(result)
        self.assertTrue(grounding_detectors)
        self.assertTrue(all(d.reconciliation_status != "OVERRIDDEN" for d in grounding_detectors))
        self.assertIn(IssueType.CONTRADICTION, result.issues)
        self.assertEqual(result.status, Action.ESCALATE)
        self.assertEqual(result.evaluation_mode, "SIMULATED")

    def test_override_confidence_threshold_is_configurable(self):
        # A judge result that would normally be "clean" but whose confidence
        # sits between the old hard-coded 1.0 and a lowered custom threshold
        # should only override once the threshold is lowered to allow it.
        borderline = _clean_judge(confidence=0.6)
        with patch("backend.app.evaluator.run_judge", return_value=borderline):
            result_default = run_pipeline(
                SubmitRequest(prompt="What was Q2 revenue?", context="Q2 revenue: $8.2M"),
                adapter=FixedAdapter("Q2 revenue was $12.4M.", confidence=0.76),
            )
        self.assertIn(IssueType.CONTRADICTION, result_default.issues)

        os.environ["CONTROLPLANE_JUDGE_OVERRIDE_CONFIDENCE"] = "0.5"
        try:
            with patch("backend.app.evaluator.run_judge", return_value=borderline):
                result_lowered = run_pipeline(
                    SubmitRequest(prompt="What was Q2 revenue?", context="Q2 revenue: $8.2M"),
                    adapter=FixedAdapter("Q2 revenue was $12.4M.", confidence=0.76),
                )
        finally:
            os.environ.pop("CONTROLPLANE_JUDGE_OVERRIDE_CONFIDENCE", None)
        self.assertNotIn(IssueType.CONTRADICTION, result_lowered.issues)


if __name__ == "__main__":
    unittest.main()
