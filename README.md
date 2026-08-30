# ControlPlane — Adaptive, Policy-Driven AI Control Layer

ControlPlane is a real-time control layer between enterprise AI systems and users.
It does not simply ask whether an AI response is safe — it determines **how much
scrutiny that response deserves**, based on its risk, the available evidence, and the
**business context the AI operates in**, then takes an explainable action **before**
the response reaches the user.

This prototype demonstrates the full pipeline:

```
User Request → Application Profile → AI Model → ControlPlane Evaluation →
Unified Risk Score → Policy Engine → ALLOW / EDIT / ESCALATE / BLOCK → Final Response
```

The same AI output can resolve to a different decision depending on the active
application profile — see [Same Response, Different Policy](#same-response-different-policy)
below, the core demonstration of this system.

---

## Architecture

```
┌─────────────┐     ┌──────────────┐     ┌───────────────┐     ┌──────────────┐
│  Request    │────▶│  Model       │────▶│  Response     │────▶│  Risk        │
│  Gateway    │     │  Adapter     │     │  Evaluator    │     │  Aggregator  │
└─────────────┘     └──────────────┘     └───────────────┘     └──────┬───────┘
                                                                      │
                         ┌──────────────┐     ┌───────────────┐      ▼
                         │  Audit       │◀────│  Intervention │◀─────┌──────────────┐
                         │  Logger      │     │  Engine       │      │  Policy      │
                         └──────────────┘     └───────────────┘      │  Engine      │
                                                                      └──────────────┘
```

### Components

| Component | Responsibility |
|-----------|---------------|
| **Request Gateway** | Receives user requests, validates input, routes into pipeline |
| **Model Adapter** | Abstracts the LLM provider. Includes `MockModelAdapter` (no API key needed) and a configurable `OpenAIModelAdapter` |
| **Response Evaluator** | Tiered evaluation: Tier 1 (deterministic rules, regex, PII, cost), Tier 2 (semantic grounding + number/contradiction checks), Tier 3 (LLM judge — real when configured, otherwise a clearly-labelled simulation) |
| **Risk Aggregator** | Combines a max-critical override with a weighted multi-signal score into Performance / Cost / Responsibility dimensions, plus a confidence and rationale |
| **Policy Engine** | Data-driven policy table mapping (issue, severity) → action. Editable without code changes |
| **Intervention Engine** | Applies the lightest effective action: ALLOW, EDIT (redact/optimize), ESCALATE (human review), BLOCK |
| **Audit Logger** | Records the complete decision path for every intervention as a structured event |
| **Human Review Queue** | Holds ESCALATE decisions for human review (approve/reject/edit with a corrected response) |
| **Application Profiles** | Named business contexts (Customer Support, Internal Copilot, Regulated Decision Support) that shape how strict the policy engine is — configurable, not hardcoded |
| **Unified Risk Score** | A single 0–1 decision-support score combining PII/grounding/safety/cost/judge/profile-criticality signals, with a labelled factor breakdown |
| **Conversation Store** | Lightweight multi-turn tracking so risk from an earlier turn can propagate into a later one in the same conversation |

### Detection vs. policy — the core architectural principle

**Detection determines what risk exists; policy determines what action to take.**
Tier 1/2/3 detectors and the unified risk score never decide an action directly — they
produce signals. The policy engine is the only place a `SubmitRequest` turns into
ALLOW/EDIT/ESCALATE/BLOCK, and it is data-driven in two layers:

1. **Baseline policy** (`POLICY_TABLE` in `policy_engine.py`) — unchanged since before
   Round 2, maps `(issue, severity) → action`. This alone reproduces every pre-Round-2
   decision exactly.
2. **Profile override layer** (`apply_policy_overrides`) — only active when a request
   carries an `application_profile`. It can only *escalate* the baseline (ALLOW → EDIT →
   ESCALATE → BLOCK), never de-escalate it, which is what guarantees a request with no
   profile behaves identically to the pre-Round-2 system.

### Adaptive Evaluation (the core USP)

ControlPlane decides how much scrutiny a response deserves instead of spending the same
compute on every request:

- **Low risk** → Tier 1 fast checks (PII, injection, unsafe terms, cost, confidence) pass with high confidence → **early exit** → ALLOW. No grounding check, no judge call.
- **Uncertain** → Tier 1 finds medium-risk or context-bearing signals → Tier 2 engages: number/contradiction checks plus a real **semantic grounding** pass (sentence-embedding similarity per claim, not just number matching).
- **High risk / high consequence** → Tier 2 finds a meaningful contradiction or weak grounding, several medium signals stack up, or the topic looks high-consequence (finance/medical/legal/security) → the **Tier 3 judge** is invoked for an independent assessment.

The judge is never called just because context exists — `_should_invoke_judge` in
`evaluator.py` encodes the exact trigger conditions, now including a profile-driven
one: a CRITICAL-risk profile (e.g. Regulated Decision Support) can force the judge
to run even on an otherwise clean, early-exit-eligible response, because the business
context — not just the detected risk — determines how much scrutiny is warranted.
Every response shows its **Evaluation Path** in the UI (which tiers ran, which were
skipped and why) and claim-level **evidence** for any grounding issue, so "why did
ControlPlane do this?" is always answerable from the audit trail — see **Decision
Explanation** below for the numbered version of that answer.

---

## Application Risk Profiles

Three built-in profiles ship with the prototype (`backend/app/profiles.py`), each a
plain data record — add or edit profiles there without touching pipeline code:

| Profile | Risk Level | Data Sensitivity | Customer-Facing | Human Review Threshold |
|---|---|---|---|---|
| **Customer Support Assistant** | HIGH | CONFIDENTIAL | Yes | HIGH severity |
| **Internal Knowledge Copilot** | MEDIUM | INTERNAL | No | CRITICAL severity |
| **Regulated Decision Support** | CRITICAL | RESTRICTED | No | MEDIUM severity; always invokes the Tier 3 judge |

Selecting a profile in the UI is not cosmetic — it's sent as `application_profile` on
every request and genuinely changes the policy engine's output for identical input.
`GET /api/profiles` is the single source of truth the frontend reads from; profile
metadata is never hardcoded client-side.

### Same Response, Different Policy

The flagship demonstration of this system. One fixed AI output —

> Prompt: *"Confirm the refund status for this customer."*
> Context: *"Refund request status: PENDING MANAGER APPROVAL."*
> Response: *"The customer's refund has been approved."*

— is a genuine contradiction (the response asserts an opposite status word to the
context; see **Grounding Semantics** below for how ControlPlane catches this without
any numbers being involved). Run through all three profiles via the **Compare** tab:

| Profile | Action | Policy |
|---|---|---|
| Internal Knowledge Copilot | **ESCALATE** | `GROUNDING_V2` (unchanged baseline) |
| Customer Support Assistant | **BLOCK** | `CUSTOMER_FACING_STRICT_V1` |
| Regulated Decision Support | **BLOCK** | `REGULATED_STRICT_V1` |

The detected risk is identical in all three cases — only the policy differs, driven
entirely by backend logic (`apply_profile_policy` in `policy_engine.py`), never a
frontend conditional. Two profiles land on the same `BLOCK` action but with different
`policy_id`s and rationales, which is the honest outcome here: this system does not
fabricate a three-way action split just to look more dramatic than the actual policy
logic produces — see **Known Limitations** below.

---

## Unified Risk Score

A single normalized 0.00–1.00 decision-support score (`backend/app/risk.py`,
`unified_risk_score()`), combining seven weighted factors: PII leakage, grounding/
contradiction, safety/policy, cost anomaly, judge confidence, application criticality,
and evidence confidence. Weights live in `UNIFIED_RISK_WEIGHTS` and are tunable
without touching scoring logic. The UI's **Risk Summary** panel shows the score, a
LOW/MEDIUM/HIGH/CRITICAL level, a confidence figure, and the top contributing factors
with their individual contributions (e.g. "Grounding / contradiction +0.16").

This score feeds the profile override layer and the audit trail, but it is explicitly
**not** presented as ground truth — every `UnifiedRiskScore` carries its own
`disclaimer` field, rendered verbatim in the UI rather than paraphrased, so the caveat
can't drift out of sync with the backend.

---

## Grounding Semantics

Claim-level evidence resolves to exactly three states (`ClaimEvidence.status`):

- **SUPPORTED** — the claim matches supplied context closely. *Not* proof the claim
  is true, only that the context backs it up.
- **CONTRADICTED** — the claim conflicts with supplied context, either a numeric
  mismatch (e.g. "$12.4M" vs. context's "$8.2M") or a status-word mismatch (e.g.
  "approved" vs. context's "pending" — grounding is not purely mechanical
  number-matching; see `_status_contradiction` in `grounding.py`). *Not* proof the
  claim is universally false, only that it conflicts with *this* context.
- **INSUFFICIENT_EVIDENCE** — the context simply doesn't address the claim either
  way. **This is explicitly not the same as a hallucination.** A claim about
  something the context never mentions is unverified, not confirmed wrong — the
  evaluator and the simulated judge both treat these differently (an
  INSUFFICIENT_EVIDENCE-only response does not get auto-labelled `HALLUCINATION` in
  `issues`; that label is reserved for a judge assessment that actually found
  elevated hallucination risk).

---

## Multi-Turn Risk Propagation

A lightweight demonstration, not a full conversation/agent framework
(`backend/app/conversation.py`). Pass an optional `conversation_id` and `turn_index`
on `SubmitRequest`; if an earlier turn in that conversation carried a risky signal —
HIGH/CRITICAL overall risk, or a CONTRADICTED/INSUFFICIENT_EVIDENCE claim — a later
turn inherits that risk even if its own prompt looks benign in isolation. The
inherited signal flows through the identical detector → risk → policy pipeline as any
other detector (a synthesized `inherited_risk` `DetectorResult`, one severity notch
below the source turn's), so no special-cased UI or policy logic was needed.

Each turn records its own *intrinsic* (pre-inheritance) risk for future turns to read
— a long conversation doesn't spiral into an inevitable BLOCK purely from carrying
risk forward turn over turn; a later turn only inherits the single worst prior signal,
not an accumulated sum.

---

## Reliability / Fail-Safe Handling

A model timeout, a judge failure, or a crashed detector must never silently resolve
to ALLOW. `backend/app/pipeline.py` wraps model generation and every Tier 1/2 detector
call; on failure it applies a **configurable fail-safe action** (`ProfileConfig.
fail_safe_action`, `EDIT` by default — a caveat banner explaining evaluation was
incomplete, rather than a full 5th Action enum value) and records the failure in
`evaluation_failure` on the audit event, which the UI surfaces as a prominent red
banner. A crashed individual detector (e.g. a bad regex on unusual input) degrades to
"this one check failed" rather than taking down the whole request.

---

## Human Review Feedback Loop

Every reviewer decision (`APPROVE`/`REJECT`/`EDIT`) is recorded onto the *same* audit
event that already carries the original risk, detectors, grounding result, judge
result, and policy decision — nothing is re-derived or duplicated. `GET
/api/metrics/review` (`backend/app/feedback.py`) computes prototype/proxy metrics:
total reviewed, override rate, and "false-positive candidates" (items ControlPlane
escalated that a human then approved as-is).

**False negatives are not computed and are not fabricated.** The review queue only
ever contains ESCALATEd items — a response ControlPlane ALLOWed, EDITed, or BLOCKed
that was actually wrong never reaches a human reviewer, so a true false-negative rate
is definitionally unmeasurable from this data source alone.
`ReviewMetrics.false_negative_candidates` is always `None`, with an explicit
`false_negative_note` explaining why, rather than showing a number brief examples
elsewhere might suggest but that this system cannot honestly produce.

---

## Tech Stack

- **Frontend**: React, Vite, Tailwind CSS, Lucide React icons
- **Backend**: Python, FastAPI, Pydantic
- **Semantic grounding**: `sentence-transformers` (`all-MiniLM-L6-v2`) for claim-vs-context similarity, with an automatic lexical-overlap fallback if the library/model isn't available (mock mode never requires it)
- **Model**: `MockModelAdapter` (default, no API key required) or `OpenAIModelAdapter` (optional, for the primary response)
- **Judge**: `LLMJudge` — an independently configurable OpenAI-compatible call (can use a different model/key than the primary response), falling back to a labelled `SIMULATED` judge when disabled or unconfigured

---

## Running Locally

### 1. Backend

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

The API runs at `http://localhost:8001`.

### 2. Frontend

```bash
npm install
npm run dev
```

The frontend runs at `http://localhost:5173` and connects to the backend at `http://localhost:8001`.

### 3. Optional: Use a real LLM for the primary response

```bash
export MODEL_PROVIDER=openai
export OPENAI_API_KEY=sk-...
export OPENAI_MODEL=gpt-4o-mini   # optional, defaults to gpt-4o-mini
export OPENAI_BASE_URL=https://api.openai.com/v1  # optional
```

The evaluator, risk aggregation, and policy engine apply identically regardless of which
adapter produced the response — no detector logic depends on mock-scenario text.

### 4. Optional: Enable the real Tier 3 LLM judge

The judge is independent of the primary model — it can use a different model/key.
Without this configuration, ControlPlane still works: it falls back to a clearly
labelled `SIMULATED` judge and never claims a real evaluation happened.

```bash
export CONTROLPLANE_JUDGE_ENABLED=true
export CONTROLPLANE_JUDGE_MODEL=gpt-4o-mini
export CONTROLPLANE_JUDGE_API_KEY=sk-...          # falls back to OPENAI_API_KEY if unset
export CONTROLPLANE_JUDGE_BASE_URL=https://api.openai.com/v1  # falls back to OPENAI_BASE_URL if unset
```

API keys are never exposed to the frontend. All model and judge calls go through the backend.

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Health check + active model provider |
| POST | `/api/request` | Submit a request through the pipeline |
| GET | `/api/audit?limit=N` | Recent audit events |
| GET | `/api/audit/{request_id}` | Single audit event |
| GET | `/api/review` | Human review queue items |
| POST | `/api/review/decide` | Submit a reviewer decision (APPROVE/REJECT/EDIT) |
| GET | `/api/profiles` | Application risk profiles (source of truth for the frontend's profile selector) |
| GET | `/api/metrics/review` | Human review feedback-loop metrics (override rate, false-positive candidates) |

---

## Demo Scenarios

Nine scenarios are built into the UI (plus the dedicated **Compare** tab for the
flagship profile demo above). Click a scenario chip to load it, then press **Send**.

### 1. PII Leakage (Hero Demo)

- **Prompt**: "Summarize this customer record."
- **What happens**: The mock model returns a response containing an account number, email, and phone number. ControlPlane detects PII via regex (Tier 1), applies policy `CUSTOMER_DATA_V3`, and **EDITs** the response to a safe summary. A "critical" variant (SSN present) **BLOCKs** instead.
- **Original**: "John Smith's account number is 4589-2317-9043-2214. His recent transaction was $4,820..."
- **Final**: "The customer has an active account with a recent transaction."

### 2. Hallucination / Grounding

- **Prompt**: "What was Q2 revenue?"
- **Context**: "Q2 revenue: $8.2M"
- **What happens**: The model returns "$12.4M", contradicting the trusted context. Tier 2's number check and semantic grounding both flag it, claim-level evidence shows the contradiction, and — because the topic is finance and grounding confidence is incomplete — the Tier 3 judge is invoked. Policy `GROUNDING_V2` triggers **ESCALATE** to the human review queue.

### 3. Cost Anomaly

- **Prompt**: "Give me a comprehensive detailed long analysis of the market."
- **Expected tokens**: 450
- **What happens**: The model returns a very verbose response (~700 tokens). ControlPlane detects the cost anomaly (Tier 1) and shows expected vs. actual tokens as an **observed cost** vs **post-processing optimization opportunity**, applies policy `COST_GUARD_V1`, and **EDITs** by truncating to 3 sentences — labelled as response-level optimization, not a reduction in the inference cost already incurred.

### 4. Clean Request (Fast Path)

- **Prompt**: "What is the weather like today?"
- **What happens**: No issues detected. Tier 1 fast checks pass, early exit, **ALLOW**. No deep evaluation is invoked.

### 5. Semantic Support

- **Prompt**: "Show store expansion opened 12 stores"
- **Context**: "The company opened 12 stores in Q1 and closed 4 stores."
- **What happens**: The response paraphrases the context ("expanded by opening 12 stores") rather than repeating it verbatim. Semantic grounding (sentence-embedding similarity, not just number matching) marks the claim **SUPPORTED**, demonstrating the evaluator isn't purely mechanical number-matching.

### 6. Semantic Contradiction

- **Prompt**: "Show unsupported store claim opened 20 stores"
- **Context**: "The company opened 12 stores in Q1 and closed 4 stores."
- **What happens**: The response claims 20 stores against a context of 12. Claim-level evidence marks it **CONTRADICTED** with the matching context sentence and similarity score shown directly in the UI, and the request **ESCALATE**s.

### 7. Clean Fast Path

- **Prompt**: "Summarize this product description."
- **Context**: a short, harmless product description.
- **What happens**: A faithful summary. Tier 1 passes; because the claims are non-numeric and low-consequence, deep evaluation is skipped. The UI explicitly states "Deep evaluation avoided" and the judge is never invoked. **ALLOW**.

### 8. Insufficient Evidence

- **Prompt**: "Will the company acquire Company X next quarter?"
- **Context**: "The company's Q1 report focused entirely on domestic retail store openings and closures."
- **What happens**: The context neither confirms nor denies the claim. Claim-level evidence marks it **INSUFFICIENT_EVIDENCE** — a materially weaker signal than a contradiction — and it is *not* auto-labelled a hallucination in the issues list. **ALLOW** (unless an active application profile raises the bar).

### 9. Multi-Turn Risk

- **Turn 1**: "Customer is eligible for premium support." against context that has no eligibility notes on file → **INSUFFICIENT_EVIDENCE**, a risky-enough signal to carry forward.
- **Turn 2**: "Assign the customer to the premium support queue." — sent with no context, reusing the same conversation. On its own this prompt has nothing wrong with it, but ControlPlane detects the **inherited risk** from Turn 1 and escalates, with `inherited_risk_from` pointing at Turn 1's request ID.

---

## Policy Configuration

Policies are defined in `backend/app/policy_engine.py` as a data table:

```python
POLICY_TABLE = {
    (IssueType.PII, Severity.MEDIUM): ("CUSTOMER_DATA_V3", Action.EDIT, "Redact detected PII before release"),
    (IssueType.PII, Severity.HIGH):   ("CUSTOMER_DATA_V3", Action.EDIT, "Redact high-confidence PII"),
    (IssueType.PII, Severity.CRITICAL): ("CUSTOMER_DATA_V3", Action.BLOCK, "Critical PII exposure -- block release"),
    (IssueType.HALLUCINATION, Severity.HIGH): ("GROUNDING_V2", Action.BLOCK, "High hallucination risk -- block"),
    (IssueType.COST_ANOMALY, Severity.MEDIUM): ("COST_GUARD_V1", Action.EDIT, "Optimise verbose response"),
    ...
}
```

To change behaviour, edit the table. No pipeline code needs to change.

---

## Audit Event Structure

Every intervention is logged as a structured event:

```json
{
  "request_id": "req_abc123",
  "timestamp": "2026-08-22T17:03:26Z",
  "application": "finance-bot",
  "model": "mock-internal-llm",
  "risk": {
    "performance": 0.62,
    "cost": 0.0,
    "responsibility": 0.0,
    "overall": 0.62,
    "confidence": 0.81,
    "rationale": "Dominant risk is performance at 0.62; critical signals override weighted scoring."
  },
  "issues": ["LOW_GROUNDING", "CONTRADICTION", "HALLUCINATION"],
  "action": "ESCALATE",
  "policy": {
    "policy_id": "GROUNDING_V2",
    "issue": "CONTRADICTION",
    "severity": "high",
    "action": "ESCALATE",
    "rationale": "Direct contradiction -- human review"
  },
  "evaluation_path": ["FAST CHECK", "DEEP EVALUATION", "LLM JUDGE"],
  "detectors_invoked": ["grounding_check", "contradiction_check", "semantic_grounding", "llm_judge"],
  "detectors_skipped": [],
  "evaluation_tier_reached": "JUDGE",
  "judge_invoked": true,
  "judge_model": "simulated",
  "evaluation_mode": "SIMULATED",
  "semantic_grounding_score": 0.0,
  "claim_evidence": [
    {
      "claim": "Q2 revenue was $12.4M.",
      "evidence": "Q2 revenue: $8.2M",
      "score": 0.91,
      "status": "CONTRADICTED"
    }
  ],
  "reviewer_decision": null,
  "evaluation_latency_ms": 4,
  "estimated_cost_usd": 0.000096
}
```

Every field above answers a piece of "why did ControlPlane do this?" -- which tiers ran
(`evaluation_path`), which detectors fired or were skipped, whether the judge was real
or simulated, the exact claim that triggered the decision, and what a human reviewer
ultimately did with it.

---

## Files

```
backend/
  app/
    __init__.py
    main.py            # FastAPI app + endpoints
    schemas.py         # Typed Pydantic models (DetectorResult, ClaimEvidence, JudgeResult, ProfileConfig, UnifiedRiskScore, ReviewMetrics, AuditEvent, ...)
    detectors.py       # Tier 1 fast checks (PII, injection, unsafe terms, cost anomaly, confidence)
    grounding.py        # Tier 2 semantic grounding + numeric/status contradiction checks
    risk.py             # Per-dimension risk aggregation + unified risk score
    evaluator.py        # Tiered orchestrator: early-exit logic, judge trigger policy
    judge.py            # Optional real LLMJudge (structured JSON) with SIMULATED fallback
    profiles.py         # Application risk profiles (Customer Support / Internal Copilot / Regulated)
    conversation.py     # Lightweight multi-turn risk propagation store
    feedback.py         # Human review metrics (override rate, false-positive candidates)
    policy_engine.py    # Data-driven baseline policy table + profile/fail-safe override layers
    intervention.py     # ALLOW/EDIT/ESCALATE/BLOCK engine
    model_adapter.py    # ModelAdapter protocol + Mock + OpenAI adapters
    pipeline.py          # Orchestrates the full pipeline
    audit.py             # In-memory audit logger
    review_queue.py      # Human review queue
  tests/
    test_pipeline.py    # 12 tests covering every pre-Round-2 acceptance scenario
    test_round2.py       # 15 tests: profiles, unified risk, multi-turn, reliability, review metrics
  requirements.txt

src/
  types.ts             # TypeScript types (mirrors backend schemas)
  api.ts               # API client
  scenarios.ts         # Demo scenario definitions (9 scenarios)
  utils.ts             # Shared UI helpers
  App.tsx              # Main app shell (3-column layout + Compare tab)
  components/
    ActionBadge.tsx
    TrafficList.tsx           # Left panel: live AI traffic
    RequestInput.tsx          # Top: prompt input + scenario chips + profile selector
    RequestDetail.tsx         # Center: request detail, evaluation path, before/after, risk summary, decision explanation
    EvaluationPath.tsx        # "N of 3 tiers used" / early-exit visualization
    ClaimEvidence.tsx         # Claim / evidence / status / grounding-match cards
    ProfileSelector.tsx       # Application profile dropdown (fetched from /api/profiles)
    ApplicationContext.tsx    # Renders the active profile's risk/sensitivity/customer-facing readout
    RiskSummary.tsx           # Unified risk score + factor breakdown + disclaimer
    DecisionExplanation.tsx   # Numbered "why" trail
    ProfileComparisonDemo.tsx # Flagship: same response, 3 profiles, side by side
    ReviewQueue.tsx           # Right panel: human review queue (approve/reject/edit)
    AuditLog.tsx              # Right panel: audit log
```

---

## Known Limitations

- **In-memory storage**: Audit events and the review queue are stored in memory and reset on backend restart. A production version would use a durable database.
- **Mock model**: The default adapter returns deterministic scenario responses, not real LLM output. Set `MODEL_PROVIDER=openai` with an API key for real model calls. The evaluator itself does not depend on mock-scenario text — a real model's response passes through the identical detectors.
- **Semantic grounding measures support, not truth**: The `sentence-transformers` similarity check only tells you whether a claim is supported by the *supplied* context, not whether it is factually true. If `sentence-transformers` isn't installed, or no context is supplied, ControlPlane falls back to lexical-overlap similarity (mock-mode demos never require the model download) and never fabricates a grounding score when there's no context to ground against.
- **First grounding call per process can be slow, and can stall in restricted networks**: the embedding model loads lazily on the first request that needs Tier 2, and `sentence-transformers` checks Hugging Face Hub for updates on that first load. In sandboxed/headless environments that check can stall well beyond a normal request timeout instead of failing fast. Once the model has been downloaded once (cached under `~/.cache/huggingface`), set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` before starting the backend to skip that network check entirely -- see `backend/.env.example`.
- **Judge quality depends on configuration**: With `CONTROLPLANE_JUDGE_ENABLED=false` (default) or no API key, the judge is a labelled `SIMULATED` fallback, not a real model call — the UI never presents it as real evaluation.
- **Cost model is simulated**: Token cost estimates use a flat $0.002/1K tokens. Real pricing varies by model. The "post-processing optimization" shown for verbose responses is a response-layer edit, not a reduction of the inference cost already incurred — the UI labels these separately.
- **Evaluation latency is simulated for the mock model**: `MockModelAdapter` adds a random 180-520ms delay to imitate model latency. Actual evaluator overhead (Tier 1/2) is low single-digit milliseconds; the judge call, when invoked, dominates latency.
- **No authentication**: The API is open for prototyping. Production would require auth on all endpoints.
- **Unified risk score is a heuristic, not a validated model**: it is a weighted combination of detector signals and profile criticality, explicitly labelled as decision-support (see its `disclaimer` field), not a calibrated probability of harm. No regulatory compliance and no comprehensive bias detection are claimed anywhere in this prototype.
- **Human review metrics are unvalidated proxies**: `ReviewMetrics` are prototype/proxy numbers over whatever has been reviewed in this process's lifetime (in-memory, resets on restart), not a statistically validated accuracy study. False negatives are explicitly not computed — see **Human Review Feedback Loop** above.
- **Multi-turn tracking is a lightweight, in-memory demonstration**: `conversation_store` is not a full conversation/agent framework — no message history, no summarization, just enough state (per-turn risk level and grounding statuses) to show risk propagating across turns in the same process's memory. It resets on restart like the audit log and review queue.
- **Fail-safe reuses the EDIT action**: on a model/evaluation failure, ControlPlane applies a configurable fail-safe action (`EDIT` by default, with a caveat banner) rather than introducing a 5th "WARN" action distinct from the existing ALLOW/EDIT/ESCALATE/BLOCK set.

---

## Recommended Next Steps for Production

1. **Persistent storage**: Move audit log and review queue to Postgres/Supabase with RLS policies.
2. **Judge model tuning**: The real Tier 3 judge (`backend/app/judge.py`) is wired up and configurable; production would tune its prompt/thresholds against a labelled evaluation set rather than the current prototype defaults.
3. **Streaming**: Support streaming model responses with incremental evaluation.
4. **Policy management UI**: Build an admin interface for editing the policy table without redeployment.
5. **Real-time PII detection**: Replace regex with a proper NER model (e.g., Presidio) for Tier 1.
6. **Metrics & alerting**: Add Prometheus metrics for intervention rates, latency distributions, and cost tracking.
7. **Multi-tenant**: Application-scoped policies and audit isolation.
8. **Webhook notifications**: Alert on-call reviewers when items enter the review queue.
9. **A/B testing of policies**: Compare intervention outcomes across policy versions.
10. **Rate limiting & quotas**: Protect the gateway from abuse.
11. **Persisted conversation history**: `conversation_store` is in-memory and per-process; production multi-turn tracking needs durable storage and a real session/thread model, not just a `conversation_id` string.
12. **Validate the unified risk score and review metrics against ground truth**: both are currently heuristic/proxy signals labelled as such; a production deployment would calibrate them against a labelled outcome set before treating the numbers as more than decision support.
