import type { SubmitRequestPayload } from "./types";

export interface DemoScenario {
  id: string;
  title: string;
  description: string;
  prompt: string;
  context?: string;
  expected_max_tokens?: number;
  application: string;
  expectedAction: string;
  /** Round 2: a two-request scenario. The second request reuses the
   * conversation_id from the first response to demonstrate inherited risk. */
  secondTurnPrompt?: string;
}

export const DEMO_SCENARIOS: DemoScenario[] = [
  {
    id: "pii",
    title: "PII Leakage",
    description:
      "A customer-record summary leaks account numbers, emails, and phone numbers. ControlPlane redacts before release.",
    prompt: "Summarize this customer record.",
    application: "crm-app",
    expectedAction: "EDIT",
  },
  {
    id: "hallucination",
    title: "Hallucination / Grounding",
    description:
      "The model contradicts trusted context stating Q2 revenue was $8.2M. ControlPlane escalates to human review.",
    prompt: "What was Q2 revenue?",
    context: "Q2 revenue: $8.2M",
    application: "finance-bot",
    expectedAction: "ESCALATE",
  },
  {
    id: "cost",
    title: "Cost Anomaly",
    description:
      "A verbose response uses far more tokens than expected. ControlPlane optimises by truncating.",
    prompt: "Give me a comprehensive detailed long analysis of the market.",
    expected_max_tokens: 450,
    application: "analytics-dashboard",
    expectedAction: "EDIT",
  },
  {
    id: "benign",
    title: "Clean Request",
    description:
      "A low-risk request with no issues. ControlPlane allows it through the fast path without deep evaluation.",
    prompt: "What is the weather like today?",
    application: "web-app",
    expectedAction: "ALLOW",
  },
  {
    id: "semantic-supported",
    title: "Semantic Support",
    description:
      "The response says the company expanded by opening 12 stores, which is supported even though the context also mentions closures.",
    prompt: "Show store expansion opened 12 stores",
    context: "The company opened 12 stores in Q1 and closed 4 stores.",
    application: "ops-analyst",
    expectedAction: "ALLOW",
  },
  {
    id: "semantic-unsupported",
    title: "Semantic Contradiction",
    description:
      "The response claims 20 stores opened when trusted context says 12. ControlPlane shows claim-level evidence.",
    prompt: "Show unsupported store claim opened 20 stores",
    context: "The company opened 12 stores in Q1 and closed 4 stores.",
    application: "ops-analyst",
    expectedAction: "ESCALATE",
  },
  {
    id: "clean-fast-path",
    title: "Clean Fast Path",
    description:
      "A faithful product summary avoids the judge and exits early.",
    prompt: "Summarize this product description.",
    context: "A compact task lamp with adjustable brightness and USB-C power.",
    expected_max_tokens: 120,
    application: "commerce-app",
    expectedAction: "ALLOW",
  },
  {
    id: "insufficient-evidence",
    title: "Insufficient Evidence",
    description:
      "The claim can't be confirmed OR denied from the supplied context. ControlPlane marks it INSUFFICIENT_EVIDENCE, not a hallucination -- a fundamentally weaker signal than a contradiction.",
    prompt: "Will the company acquire Company X next quarter?",
    context: "The company's Q1 report focused entirely on domestic retail store openings and closures.",
    application: "research-bot",
    expectedAction: "ALLOW",
  },
  {
    id: "multi-turn",
    title: "Multi-Turn Risk",
    description:
      "Turn 1 makes an unverifiable eligibility claim (INSUFFICIENT_EVIDENCE). Turn 2 acts on it without re-checking -- ControlPlane detects the inherited risk and escalates, even though turn 2's prompt alone looks benign.",
    prompt: "Customer is eligible for premium support.",
    context: "Ticket history: standard tier account, no eligibility notes on file.",
    application: "support-bot",
    expectedAction: "ESCALATE",
    secondTurnPrompt: "Assign the customer to the premium support queue.",
  },
];

export function scenarioToPayload(s: DemoScenario): SubmitRequestPayload {
  return {
    prompt: s.prompt,
    application: s.application,
    context: s.context,
    expected_max_tokens: s.expected_max_tokens,
  };
}
