export type Outcome = "CLOSE" | "ESCALATE";
export type User = { username: string; role: "investigator" | "viewer" };
export type Finding = { claim: string; citations: string[] };

export type AlertRow = {
  alert_id: string;
  account_id: string;
  alert_date: string;
  rules: string[];
  reason: string;
  status: "open" | "closed" | "escalated";
  customer_name: string;
  industry: string;
  investigation_status: string | null;
  recommendation: Outcome | null;
};

export type AlertPage = {
  alerts: AlertRow[];
  total: number;
  page_size: number;
  counts?: Record<"total" | "open" | "escalated" | "closed" | "waiting", number>;
};

export type AlertDetail = AlertRow & {
  entity_type: string;
  risk_rating: string;
  relationship_years: number;
  expected_monthly_turnover_usd: number;
  bank_name: string;
};

export type Evidence = { kind: string; data: Record<string, unknown> };

export type Investigation = {
  investigation_id: string;
  alert_id: string;
  account_id: string;
  customer_name: string;
  reason: string;
  rules: string[];
  alert_date: string;
  status: "running" | "awaiting_review" | "approved" | "rejected" | "failed";
  recommendation: Outcome | null;
  report: {
    recommendation: Outcome;
    confidence: "low" | "medium" | "high";
    summary: string;
    reasons_to_escalate: Finding[];
    reasons_to_close: Finding[];
    missing_information: string[];
  } | null;
  evidence: Record<string, Evidence> | null;
  usage: Record<string, number> | null;
  error: string | null;
  decided_by: string | null;
  decided_at: string | null;
  final_outcome: Outcome | null;
  decision_note: string | null;
  is_example: boolean;
  audit: { created_at: string; actor: string; event: string; details: Record<string, unknown> }[];
};

export type ExampleRow = {
  investigation_id: string;
  alert_id: string;
  reason: string;
  rules: string[];
  recommendation: Outcome;
  status: "approved" | "rejected";
  final_outcome: Outcome;
  summary: string;
};

export type Score = {
  alerts: number;
  accuracy: number;
  accuracy_95: [number, number];
  recall: number | null;
  false_alarm_rate: number | null;
};

export type Metrics = {
  baseline?: {
    simple_rules: Score;
    escalate_everything: Score;
    laundering_accounts: number;
    laundering_accounts_without_alert: number;
  };
  agent?: {
    model: string;
    agent: Score;
    simple_rules_same_alerts: Score;
    reports_with_valid_citations_first_draft: number;
    median_seconds_without_waiting: number;
    mean_cost_usd_at_paid_prices: number | null;
  };
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, body?: unknown): Promise<T> {
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "The server cannot be reached. Check your connection and try again.");
  }
  const text = await reply.text();
  let data: unknown = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    // A crash page is not JSON. The status code below is enough.
  }
  if (!reply.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    const message = Array.isArray(detail)
      ? detail.map((d: { msg: string }) => d.msg.replace("Value error, ", "")).join(". ")
      : typeof detail === "string"
        ? detail
        : `Something went wrong on the server (error ${reply.status}).`;
    throw new ApiError(reply.status, message);
  }
  return data as T;
}

const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 0,
});
const cents = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });
export const exactMoney = (value: unknown) => cents.format(Number(value));
export const money = (value: unknown) => usd.format(Number(value));
export const percent = (value: number | null | undefined) =>
  value == null ? "–" : `${(value * 100).toFixed(1)}%`;

export const RULE_NAMES: Record<string, string> = {
  FAN_IN: "Fan-in",
  FAN_OUT: "Fan-out",
  PASS_THROUGH: "Pass-through",
};
