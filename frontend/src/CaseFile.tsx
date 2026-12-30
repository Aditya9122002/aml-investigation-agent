import { type ReactNode, useState } from "react";
import { type Evidence, exactMoney, type Finding, type Investigation } from "./api";
import { FlowMap } from "./FlowMap";

const EVENTS: Record<string, string> = {
  investigation_started: "Started the investigation",
  case_opened: "Opened the customer profile and alert",
  tool_used: "Looked something up",
  report_written: "Wrote the report",
  citations_checked: "Checked every claim against its evidence",
  waiting_for_human: "Stopped and waited for a person",
  human_decision: "Made the final decision",
  investigation_failed: "Could not finish",
  published_as_example: "Published as a public example",
  removed_from_examples: "Removed from public examples",
};
const TOOLS: Record<string, string> = {
  get_account_overview: "Read an account profile",
  list_transactions: "Listed transactions",
  ask_money_flow: "Followed the money",
  search_rbi_rules: "Searched the RBI rules",
};

const QUESTIONS: Record<string, string> = {
  fan_in: "Received from many accounts in one day?",
  fan_out: "Sent to many accounts in one day?",
  cycle: "Did the money come back?",
  pass_through: "Was money sent on the day it came in?",
  top_counterparties: "Who does this account trade with most?",
};

export const outcomeWord = (outcome: string | null) =>
  outcome === "ESCALATE" ? "Escalate" : outcome === "CLOSE" ? "Close" : "–";

export function Outcome({ value }: { value: string | null }) {
  return <span className={`outcome ${value?.toLowerCase() ?? ""}`}>{outcomeWord(value)}</span>;
}

function label(key: string) {
  if (key === "ts") return "Time";
  const words = key.replace(/_usd$/, " (USD)").replaceAll("_", " ");
  return words[0].toUpperCase() + words.slice(1);
}

function show(key: string, value: unknown): ReactNode {
  if (value === null || value === undefined) return "–";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (key === "question") return QUESTIONS[String(value)] ?? String(value);
  if (key.endsWith("_usd")) return exactMoney(value);
  if (typeof value === "number") return value.toLocaleString("en-US", { maximumFractionDigits: 8 });
  if (Array.isArray(value)) {
    if (value.length && typeof value[0] === "object") {
      return (
        <ul className="plain">
          {value.map((item, i) => (
            <li key={i}>
              {Object.entries(item as object)
                .map(([k, v]) => `${label(k)}: ${k.endsWith("_usd") ? exactMoney(v) : v}`)
                .join(", ")}
            </li>
          ))}
        </ul>
      );
    }
    if (key === "path") return value.join(" → ");
    return value.map((item, i) => (
      <span key={i} className="id item">
        {String(item)}
      </span>
    ));
  }
  if (typeof value === "object") return <Fields data={value as Record<string, unknown>} />;
  return String(value).replace("T", " ");
}

function Fields({ data }: { data: Record<string, unknown> }) {
  // The question a money-flow check answers comes before its answer.
  const entries = Object.entries(data).sort(
    ([a], [b]) => Number(b === "question") - Number(a === "question"),
  );
  return (
    <dl>
      {entries.map(([key, value]) => (
        <div key={key}>
          <dt>{label(key)}</dt>
          <dd>{show(key, value)}</dd>
        </div>
      ))}
    </dl>
  );
}

const KINDS: Record<string, string> = {
  alert: "The alert",
  account: "Account profile",
  transaction: "Transaction",
  graph: "Money-flow check",
};

const TONES = {
  escalate: "M12 19V6M6 11.5l6-6 6 6",
  close: "M5 12.5l4.5 4.5L19 7.5",
};

export function Findings({
  title,
  tone,
  items,
  selected,
  onSelect,
}: {
  title: string;
  tone: keyof typeof TONES;
  items: Finding[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <section className={`findings ${tone}`}>
      <h3>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d={TONES[tone]} />
        </svg>
        {title}
      </h3>
      {items.length === 0 && <p className="quiet">The agent found none it could prove.</p>}
      <ul>
        {items.map((item, i) => (
          <li key={i}>
            <p>{selected && item.citations.includes(selected) ? <mark>{item.claim}</mark> : item.claim}</p>
            <div className="citations">
              {item.citations.map((id) => (
                <button key={id} type="button" aria-pressed={selected === id} onClick={() => onSelect(id)}>
                  {id}
                </button>
              ))}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function EvidenceRecord({ id, item, onClose }: { id: string | null; item?: Evidence; onClose: () => void }) {
  if (!id || !item) {
    return <p className="record quiet empty">Select a source next to a claim to see the proof behind it.</p>;
  }
  const { page, content, ...rest } = item.data as { page?: number; content?: string };
  return (
    <aside className="record" aria-live="polite" aria-label="Selected proof">
      <header>
        <h3>{item.kind === "rule" ? `RBI rules, page ${page}` : (KINDS[item.kind] ?? "Evidence")}</h3>
        <span className="id">{id}</span>
        <button type="button" onClick={onClose}>
          Close
        </button>
      </header>
      {item.kind === "rule" ? <blockquote>{content}</blockquote> : <Fields data={rest} />}
    </aside>
  );
}

/** Claims on the left, their proof on the right. Selecting a source marks both. */
function Proof({
  escalate,
  close,
  missing = [],
  evidence,
  account,
}: {
  escalate: Finding[];
  close: Finding[];
  missing?: string[];
  evidence: Record<string, Evidence>;
  account: string;
}) {
  // On a phone the proof covers part of the screen, so it opens only when asked for.
  const [selected, setSelected] = useState<string | null>(() => {
    if (!window.matchMedia("(min-width: 861px)").matches) return null;
    const cited = [...escalate, ...close].flatMap((finding) => finding.citations);
    return cited.find((id) => evidence[id]?.kind === "graph") ?? cited[0] ?? null;
  });
  return (
    <div className="proof">
      <div className="claims">
        <Findings title="Reasons to escalate" tone="escalate" items={escalate} selected={selected} onSelect={setSelected} />
        <Findings title="Reasons to close" tone="close" items={close} selected={selected} onSelect={setSelected} />
        {missing.length > 0 && (
          <section className="findings">
            <h3>What the agent could not find out</h3>
            <ul>
              {missing.map((text) => (
                <li key={text}>
                  <p>{text}</p>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <div className="evidence">
        <FlowMap evidence={evidence} account={account} selected={selected} />
        <EvidenceRecord id={selected} item={selected ? evidence[selected] : undefined} onClose={() => setSelected(null)} />
      </div>
    </div>
  );
}

export function AuditTrail({ lines }: { lines: Investigation["audit"] }) {
  return (
    <ol className="audit">
      {lines.map((line, i) => (
        <li key={i}>
          <time dateTime={line.created_at}>{new Date(line.created_at).toLocaleTimeString()}</time>
          <span>
            <b>{line.actor}</b>{" "}
            {line.event === "tool_used"
              ? (TOOLS[String(line.details.tool)] ?? "Tried an unknown tool")
              : (EVENTS[line.event] ?? line.event)}
            {line.event === "tool_used" && Boolean(line.details.error) && " (refused)"}
          </span>
        </li>
      ))}
    </ol>
  );
}

const LEVELS = ["low", "medium", "high"];

function Confidence({ value }: { value: "low" | "medium" | "high" }) {
  return (
    <p className="confidence">
      <span aria-hidden="true">
        {LEVELS.map((level, i) => (
          <i key={level} className={i <= LEVELS.indexOf(value) ? "on" : ""} />
        ))}
      </span>
      {value[0].toUpperCase() + value.slice(1)} confidence
    </p>
  );
}

export function CaseFile({ data, children }: { data: Investigation; children?: ReactNode }) {
  const { report, evidence } = data;
  if (!report || !evidence) return null;
  const decided = data.status === "approved" || data.status === "rejected";
  // The public page never shows a login name. The server sends "investigator" instead.
  const person = data.decided_by === "investigator" ? "The investigator" : data.decided_by;
  return (
    <>
      <section className={decided ? "card verdict decided" : "card verdict"}>
        <div>
          <h2>The agent recommends</h2>
          <Outcome value={report.recommendation} />
          <Confidence value={report.confidence} />
        </div>
        {decided && (
          <div>
            <h2>The person decided</h2>
            <Outcome value={data.final_outcome} />
            <p className="quiet">
              {person} {data.status === "approved" ? "agreed with" : "overruled"} the agent on{" "}
              {new Date(data.decided_at!).toLocaleDateString()}.
            </p>
          </div>
        )}
        <div className="summary">
          <p>{report.summary}</p>
          {data.decision_note && (
            <blockquote>
              {person} wrote: {data.decision_note}
            </blockquote>
          )}
        </div>
      </section>

      <Proof
        escalate={report.reasons_to_escalate}
        close={report.reasons_to_close}
        missing={report.missing_information}
        evidence={evidence}
        account={data.account_id}
      />

      {children}

      <section className="trail">
        <h2>Audit trail</h2>
        <AuditTrail lines={data.audit} />
      </section>
    </>
  );
}
