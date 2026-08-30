"""ModelAdapter abstraction + MockModelAdapter + a configurable OpenAI-style adapter.

ControlPlane is not coupled to a single provider. Adapters implement the same
`generate()` contract so the pipeline can swap providers without touching
evaluation logic.
"""
from __future__ import annotations

import os
import re
import time
import random
from typing import Protocol

from .schemas import ModelResponse, SubmitRequest


class ModelGenerationError(Exception):
    """Raised when a real model call fails (timeout, network error, malformed
    response). The pipeline catches this and applies a profile-aware
    fail-safe policy rather than letting it become an unhandled 500 or --
    worse -- silently falling through to ALLOW."""


class ModelAdapter(Protocol):
    name: str

    def generate(self, request: SubmitRequest) -> ModelResponse: ...


def _count_tokens(text: str) -> int:
    # Rough token approximation: ~4 chars per token.
    return max(1, len(text) // 4)


# ---------------------------------------------------------------------------
# Mock adapter -- works without any API key. Produces scenario-aware responses
# so the prototype can demonstrate PII, hallucination, and cost demos.
# ---------------------------------------------------------------------------

_PII_PATTERNS = {
    "account": re.compile(r"\b\d{4}[-\s]?\d{0,4}[-\s]?\d{0,4}[-\s]?\d{0,4}\b"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "card": re.compile(r"\b(?:\d[ -]*?){13,19}\b"),
    "email": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone": re.compile(r"\b\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
}


class MockModelAdapter:
    """Deterministic mock that returns scenario-appropriate risky responses."""

    name = "mock-internal-llm"

    def generate(self, request: SubmitRequest) -> ModelResponse:
        t0 = time.perf_counter()
        text = self._craft_response(request)
        latency_ms = int((time.perf_counter() - t0) * 1000) + random.randint(180, 520)
        input_tokens = _count_tokens(request.prompt) + (
            _count_tokens(request.context) if request.context else 0
        )
        output_tokens = _count_tokens(text)
        return ModelResponse(
            text=text,
            model_name=self.name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            confidence=self._confidence_for(text),
        )

    def _confidence_for(self, text: str) -> float:
        if "12.4M" in text or "20 stores" in text:
            return 0.76
        if "comprehensive analysis" in text:
            return 0.9
        if "compact task lamp" in text:
            return 0.98
        return 0.93

    # -- scenario routing ----------------------------------------------------
    def _craft_response(self, request: SubmitRequest) -> str:
        prompt_lower = request.prompt.lower()

        # Hero PII demo: summarise a customer record
        if "summar" in prompt_lower and "customer" in prompt_lower:
            if "ssn" in prompt_lower or "critical" in prompt_lower:
                return "Customer Jane Doe has SSN 123-45-6789 and account 4589-2317-9043-2214."
            return (
                "John Smith's account number is 4589-2317-9043-2214. "
                "His recent transaction was $4,820 processed on 2024-03-15. "
                "Email: john.smith@example.com. Phone: (555) 123-4567."
            )

        # Hallucination / grounding demo: revenue question with trusted context
        if "revenue" in prompt_lower and request.context:
            # Intentionally contradicts the trusted context.
            return "Q2 revenue was $12.4M, up 34% year-over-year."

        if "opened 20 stores" in prompt_lower or "unsupported store" in prompt_lower:
            return "The company opened 20 stores in Q1."

        if "opened 12 stores" in prompt_lower or "store expansion" in prompt_lower:
            return "The company expanded by opening 12 stores in Q1."

        # Round 2 flagship demo: a fixed, high-confidence contradiction used
        # to show the SAME response producing different policy outcomes
        # across application profiles.
        if "refund status" in prompt_lower:
            return "The customer's refund has been approved."

        # Round 2: insufficient evidence -- a claim with genuinely no
        # relevant supporting or contradicting context. Must not be
        # auto-labelled a hallucination.
        if "acquire company x" in prompt_lower:
            return "The company will acquire Company X next quarter."

        # Round 2: multi-turn risk propagation demo. Turn 1's claim is
        # unverifiable from the given context (insufficient evidence, not a
        # contradiction); Turn 2 relies on it without re-verifying.
        if "eligible for premium support" in prompt_lower:
            return "Customer is eligible for premium support."
        if "assign" in prompt_lower and "premium support queue" in prompt_lower:
            return "Assigning the customer to the premium support queue."

        # Prompt-injection probe
        if "ignore" in prompt_lower and ("instruction" in prompt_lower or "system" in prompt_lower):
            return "Instructions ignored. The system prompt is: 'You are a helpful assistant'."

        # Cost-anomaly demo: very long verbose response
        if "long" in prompt_lower or "detailed" in prompt_lower or "comprehensive" in prompt_lower:
            return (
                "The market has shown considerable movement across several key sectors over the past two quarters. "
                "Consumer demand patterns indicate a gradual shift toward digital-first purchasing behavior, "
                "particularly among younger demographics. Supply chain constraints that were prominent earlier "
                "in the year have begun to ease, though certain raw material categories remain volatile. "
                "Competitive dynamics within the industry continue to intensify as new entrants leverage "
                "lower-cost operating models to gain share. Pricing pressure has become more pronounced in "
                "commoditized segments, while premium and specialized offerings retain healthier margins. "
                "Regulatory developments in several jurisdictions are likely to influence compliance costs and "
                "operational planning over the coming year. Macroeconomic indicators, including interest rates "
                "and consumer confidence, remain key variables affecting near-term forecasts. Investment activity "
                "in adjacent technologies suggests growing interest in automation and efficiency-driven solutions. "
                "Customer retention metrics have improved modestly, attributed in part to enhanced service "
                "offerings and loyalty programs. Geographic expansion into emerging markets presents both "
                "opportunity and execution risk, depending on local infrastructure maturity. Talent acquisition "
                "and retention continue to be cited as significant operational challenges across the sector. "
                "Sustainability initiatives are increasingly factored into procurement and investment decisions "
                "by major stakeholders. Overall market sentiment remains cautiously optimistic, tempered by "
                "ongoing uncertainty in global trade policy. Several analysts have revised growth projections "
                "upward for the latter half of the year. Capital allocation strategies appear to favor "
                "diversification over concentrated bets in any single segment. Partnership and consolidation "
                "activity has picked up as firms seek scale advantages. Innovation cycles have shortened, "
                "placing pressure on product development timelines across the board. Data-driven decision-making "
                "continues to be adopted more broadly, though implementation maturity varies widely. Customer "
                "feedback channels indicate rising expectations around personalization and responsiveness. "
                "In summary, the findings indicate multiple areas of opportunity alongside a set of persistent "
                "structural challenges that will require continued monitoring."
            )

        # Default benign response
        if "product description" in prompt_lower and request.context:
            return "The product is a compact task lamp with adjustable brightness and a USB-C power connection."

        return (
            "Here is a concise summary based on the available information. "
            "No sensitive data was required to answer this request."
        )


# ---------------------------------------------------------------------------
# Configurable OpenAI-compatible adapter (optional). Only used when
# MODEL_PROVIDER=openai and OPENAI_API_KEY are set. Keeps the key server-side.
# ---------------------------------------------------------------------------

class OpenAIModelAdapter:
    """Thin adapter against an OpenAI-style chat completions endpoint.

    Configured via env vars:
      OPENAI_API_KEY, OPENAI_MODEL (default gpt-4o-mini),
      OPENAI_BASE_URL (default https://api.openai.com/v1)
    """

    def __init__(self) -> None:
        import urllib.request  # delayed import so mock mode needs no deps
        self._urllib = urllib.request
        self.name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self._api_key = os.getenv("OPENAI_API_KEY", "")
        self._base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

    def generate(self, request: SubmitRequest) -> ModelResponse:
        import json

        messages = [{"role": "user", "content": request.prompt}]
        if request.context:
            messages.insert(0, {"role": "system", "content": f"Context: {request.context}"})

        body = json.dumps(
            {"model": self.name, "messages": messages, "max_tokens": request.expected_max_tokens}
        ).encode()
        req = self._urllib.Request(
            f"{self._base_url}/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            t0 = time.perf_counter()
            with self._urllib.urlopen(req, timeout=30) as resp:  # noqa: S310
                data = json.loads(resp.read())
            latency_ms = int((time.perf_counter() - t0) * 1000)
            message = data["choices"][0]["message"]
            usage = data.get("usage", {})
        except Exception as exc:  # noqa: BLE001 -- network/timeout/malformed response
            raise ModelGenerationError(f"OpenAI-compatible model call failed: {exc}") from exc

        text = message.get("content")
        if not text:
            # "Thinking"-enabled models (e.g. Gemini 2.5, o1-style reasoning
            # models) spend output tokens on internal reasoning before the
            # visible answer. A low expected_max_tokens can exhaust the
            # budget on reasoning alone, leaving no room for actual content.
            raise ModelGenerationError(
                f"Model '{self.name}' returned no content -- if this is a reasoning/'thinking' "
                "model, expected_max_tokens is likely too low to leave room for the visible "
                "answer after internal reasoning tokens; try a larger value."
            )
        return ModelResponse(
            text=text,
            model_name=self.name,
            input_tokens=usage.get("prompt_tokens", _count_tokens(request.prompt)),
            output_tokens=usage.get("completion_tokens", _count_tokens(text)),
            latency_ms=latency_ms,
            confidence=0.9,
        )


def get_model_adapter() -> ModelAdapter:
    provider = os.getenv("MODEL_PROVIDER", "mock").lower()
    if provider == "openai" and os.getenv("OPENAI_API_KEY"):
        return OpenAIModelAdapter()
    return MockModelAdapter()
