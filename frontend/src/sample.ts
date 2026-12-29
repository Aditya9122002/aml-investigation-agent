import type { Evidence, Finding } from "./api";

/**
 * Part of a real practice run on ALERT-0006 with openai/gpt-oss-120b, 2026-12-29. The claims are
 * word for word. As in the app, account codes are swapped back to the (synthetic) account numbers.
 */
export const SAMPLE_ACCOUNT = "254595-8140675C1";

const transfer = (id: number, time: string, from: string, usd: number, btc: number): [string, Evidence] => [
  `TXN-${id}`,
  {
    kind: "transaction",
    data: {
      ts: `2022-09-04 ${time}:00`,
      from_account: from,
      to_account: SAMPLE_ACCOUNT,
      amount_usd: usd,
      amount_paid: btc,
      currency_paid: "Bitcoin",
    },
  },
];

const transfers = [
  transfer(2265103, "21:07", "54219-8140674D1", 2344.52, 0.197443),
  transfer(2265101, "21:08", "154148-8140672B1", 452.18, 0.03808),
  transfer(2265102, "21:13", "255063-814067701", 2265.55, 0.190793),
  transfer(2265099, "21:20", "254565-814067261", 1102.51, 0.092848),
  transfer(2265098, "21:23", "154148-814067611", 2760.67, 0.232489),
  transfer(2265100, "21:24", "15-814067211", 236.37, 0.019906),
  transfer(2265097, "21:28", "54219-814068E01", 692.71, 0.058336),
];

export const SAMPLE_EVIDENCE: Record<string, Evidence> = {
  "ALERT-1": {
    kind: "alert",
    data: {
      account_id: SAMPLE_ACCOUNT,
      alert_date: "2022-09-04",
      reason: "Account received money from 7 different accounts in one day",
    },
  },
  "GRAPH-1": {
    kind: "graph",
    data: {
      question: "fan_in",
      day: "2022-09-04",
      total_usd: 9854.51,
      different_counterparties: 7,
      transactions: transfers.map(([id]) => id),
    },
  },
  "GRAPH-2": {
    kind: "graph",
    data: {
      question: "top_counterparties",
      counterparties: transfers
        .map(([, item]) => ({ account_id: item.data.from_account, received_usd: item.data.amount_usd }))
        .sort((a, b) => Number(b.received_usd) - Number(a.received_usd)),
    },
  },
  "ACCOUNT-1": {
    kind: "account",
    data: {
      industry: "Logistics",
      risk_rating: "low",
      relationship_years: 7,
      received_usd: 9854.51,
      sent_usd: 0,
    },
  },
  ...Object.fromEntries(transfers),
};

export const SAMPLE_ESCALATE: Finding[] = [
  {
    claim: `${SAMPLE_ACCOUNT} received money from several distinct counterparties on a single day, triggering the bank's FAN_IN alert.`,
    citations: ["ALERT-1", "GRAPH-1"],
  },
  {
    claim:
      "All inbound transactions were in Bitcoin and ranged from $236.37 to $2,760.67, showing a concentration of crypto inflows on one day.",
    citations: ["GRAPH-2", ...transfers.map(([id]) => id)],
  },
];
export const SAMPLE_CLOSE: Finding[] = [
  {
    claim: "No outgoing transfers were observed, reducing the risk of immediate fund movement.",
    citations: ["ACCOUNT-1"],
  },
];
