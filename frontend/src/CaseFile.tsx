import { type ReactNode, useState } from "react";
import { type Evidence, type Finding, type Investigation, money } from "./api";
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

export const outcomeWord = (outcome: string | null) =>
  outcome === "ESCALATE" ? "Escalate" : outcome === "CLOSE" ? "Close" : "–";

export function Outcome({ value }: { value: string | null }) {
  return <span className={`outcome ${value?.toLowerCase() ?? ""}`}>{outcomeWord(value)}</span>;
}

function label(key: string) {
  const words = key.replace(/_usd$/, " (USD)").replaceAll("_", " ");
  return words[0].toUpperCase() + words.slice(1);
}

function show(key: string, value: unknown): ReactNode {
  if (value === null || value === undefined) return "–";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (key.endsWith("_usd")) return money(value);
  if (typeof value === "number") return value.toLocaleString("en-US");
  if (Array.isArray(value)) {
    if (value.length && typeof value[0] === "object") {
      return (
        <ul className="plain">
          {value.map((item, i) => (
            <li key={i}>
              {Object.entries(item as object)
                .map(([k, v]) => `${label(k)}: ${k.endsWith("_usd") ? money(v) : v}`)
                .join(", ")}
            </li>
          ))}
        </ul>
      );
    }
    return key === "path" ? value.join(" → ") : value.join(", ");
  }
  if (typeof value === "object") return <Fields data={value as Record<string, unknown>} />;
  return String(value).replace("T", " ");
}

function Fields({ data }: { data: Record<string, unknown> }) {
  return (
    <dl>
      {Object.entries(data).map(([key, value]) => (
        <div key={key}>
          <dt>{label(key)}</dt>
          <dd>{show(key, value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Findings({
  title,
  empty,
  items,
  selected,
  onSelect,
}: {
  title: string;
  empty: string;
  items: Finding[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <section className="findings">
      <h3>{title}</h3>
      {items.length === 0 && <p className="quiet">{empty}</p>}
      <ul>
        {items.map((item, i) => (
          <li key={i}>
            <p>{item.claim}</p>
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

function EvidencePanel({ id, item }: { id: string | null; item: Evidence | undefined }) {
  return (
    <aside className="evidence" aria-live="polite">
      <h3>{id && item ? id : "Evidence"}</h3>
      {id && item ? (
        <Fields data={item.data} />
      ) : (
        <p className="quiet">Select a citation next to a claim to see the proof behind it.</p>
      )}
    </aside>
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

export function CaseFile({ data, children }: { data: Investigation; children?: ReactNode }) {
  const [selected, setSelected] = useState<string | null>(null);
  const { report, evidence } = data;
  if (!report || !evidence) return null;
  const decided = data.status === "approved" || data.status === "rejected";
  return (
    <>
      <section className="verdict">
        <div>
          <h2>
            The agent recommends: <Outcome value={report.recommendation} />
          </h2>
          <p>{report.summary}</p>
          <p className="quiet">Confidence: {report.confidence}</p>
        </div>
        {decided && (
          <div className="final">
            <h2>
              Final decision: <Outcome value={data.final_outcome} />
            </h2>
            <p>
              {data.decided_by} {data.status === "approved" ? "agreed with" : "overruled"} the agent
              on {new Date(data.decided_at!).toLocaleDateString()}.
            </p>
            {data.decision_note && <blockquote>{data.decision_note}</blockquote>}
          </div>
        )}
      </section>

      <div className="case-grid">
        <div>
          <Findings
            title="Reasons to escalate"
            empty="The agent found none it could prove."
            items={report.reasons_to_escalate}
            selected={selected}
            onSelect={setSelected}
          />
          <Findings
            title="Reasons to close"
            empty="The agent found none it could prove."
            items={report.reasons_to_close}
            selected={selected}
            onSelect={setSelected}
          />
          {report.missing_information.length > 0 && (
            <section className="findings">
              <h3>What is missing</h3>
              <ul>
                {report.missing_information.map((text) => (
                  <li key={text}>
                    <p>{text}</p>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
        <EvidencePanel id={selected} item={selected ? evidence[selected] : undefined} />
      </div>

      {children}

      <section>
        <h2>Where the money went</h2>
        <FlowMap evidence={evidence} account={data.account_id} />
      </section>

      <section>
        <h2>Audit trail</h2>
        <AuditTrail lines={data.audit} />
      </section>
    </>
  );
}
