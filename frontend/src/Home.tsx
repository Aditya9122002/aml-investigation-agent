import { type ReactNode, useState } from "react";
import { type ExampleRow, type Metrics, percent, type Score, type User } from "./api";
import { EvidenceRecord, Findings, Outcome } from "./CaseFile";
import { FlowMap } from "./FlowMap";
import { SAMPLE_ACCOUNT, SAMPLE_CLOSE, SAMPLE_ESCALATE, SAMPLE_EVIDENCE } from "./sample";
import { Loading, Pattern, Problem, useData } from "./ui";

function ScoreTable({ rows }: { rows: [string, Score][] }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            <th>Method</th>
            <th className="num">Alerts tested</th>
            <th className="num">Correct</th>
            <th className="num">Suspicious cases caught</th>
            <th className="num">Innocent cases escalated</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([name, s]) => (
            <tr key={name}>
              <td>{name}</td>
              <td className="num">{s.alerts}</td>
              <td className="num">
                {percent(s.accuracy)}{" "}
                <small>
                  ({percent(s.accuracy_95[0])} to {percent(s.accuracy_95[1])})
                </small>
              </td>
              <td className="num">{percent(s.recall)}</td>
              <td className="num">{percent(s.false_alarm_rate)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Results() {
  const { data, error, load } = useData<Metrics>("/metrics");
  if (error) return <Problem onRetry={load}>{error.message}</Problem>;
  if (!data) return <Loading />;
  const { agent, baseline } = data;
  if (!baseline && !agent) return <p className="quiet">No test results have been recorded yet.</p>;
  const rows: [string, Score][] = agent
    ? [
        ["AI agent", agent.agent],
        ["Simple rules, same alerts", agent.simple_rules_same_alerts],
      ]
    : [
        ["Simple rules", baseline!.simple_rules],
        ["Escalate everything", baseline!.escalate_everything],
      ];
  return (
    <>
      <ScoreTable rows={rows} />
      <p className="quiet">
        Brackets show the 95% range for the true rate.{" "}
        {agent
          ? `${percent(agent.reports_with_valid_citations_first_draft)} of reports passed every citation check on the first draft. A run took ${agent.median_seconds_without_waiting} seconds (median, without rate-limit waits).`
          : "The agent has not been tested yet. These are the scores it has to beat."}
      </p>
      {baseline && (
        <p className="quiet">
          {baseline.laundering_accounts_without_alert.toLocaleString("en-US")} of{" "}
          {baseline.laundering_accounts.toLocaleString("en-US")} laundering accounts in the sample
          never raised an alert. No agent can catch those, because it only sees alerts.
        </p>
      )}
    </>
  );
}

/** The first thing a visitor sees is the product working: pick a source and its money lights up. */
function Hero({ user }: { user: User | null | undefined }) {
  const [selected, setSelected] = useState("GRAPH-1");
  const [asked, setAsked] = useState(false); // on a phone the proof covers the page, so wait for a tap
  const select = (id: string) => (setSelected(id), setAsked(true));
  return (
    <>
      <div className="band hero">
        <header>
          <div className="pitch">
            <h1>
              <span>AI does the research.</span> <span>A person decides.</span>
            </h1>
            <p>
              This agent investigates money-laundering alerts at a bank. It follows the money, reads the
              RBI rules, and writes a report where every claim links to its proof.
            </p>
            <p className="actions">
              <a className="button" href={user ? "#/alerts" : "#/login"}>
                {user ? "Open the alerts" : "Log in to investigate"}
              </a>
              <a
                href="#how"
                onClick={(event) => {
                  event.preventDefault(); // the address after # is the page, so scroll by hand
                  document.getElementById("how")?.scrollIntoView({ behavior: "smooth" });
                }}
              >
                How it works
              </a>
            </p>
          </div>
          <FlowMap evidence={SAMPLE_EVIDENCE} account={SAMPLE_ACCOUNT} selected={selected} />
        </header>
      </div>
      <section className={asked ? "demo asked" : "demo"} aria-label="Example report">
        <p className="quiet">
          From a real practice run on alert ALERT-0006. Pick a source, such as GRAPH-1 or a TXN number, and its money lights up above.
        </p>
        <div>
          <Findings title="Reasons to escalate" tone="escalate" items={SAMPLE_ESCALATE} selected={selected} onSelect={select} />
          <Findings title="Reasons to close" tone="close" items={SAMPLE_CLOSE} selected={selected} onSelect={select} />
          <EvidenceRecord id={selected} item={SAMPLE_EVIDENCE[selected]} onClose={() => setAsked(false)} />
        </div>
      </section>
    </>
  );
}

const STEPS: [string, string, ReactNode][] = [
  ["An alert arrives", "A simple rule noticed something, such as seven payments in one day.", <path d="M12 4v10M12 18.5v.5" />],
  ["It follows the money", "Who paid whom, how much, and did any of it come back?", <path d="M3 5c8 0 9 7 18 7M3 12h18M3 19c8 0 9-7 18-7" />],
  ["It reads the rules", "It looks up what the RBI asks a bank to watch for.", <path d="M5 4h11l3 3v13H5zM9 10h6M9 14h6" />],
  ["It writes a report", "Code checks every source and number. Claims without proof are removed.", <path d="M4 12.5l5 5L20 6.5" />],
  ["A person decides", "The agent stops here. Only an investigator can close or escalate.", <path d="M12 12a4 4 0 100-8 4 4 0 000 8zM4.5 20c.8-4 3.8-5.5 7.5-5.5s6.7 1.5 7.5 5.5" />],
];

const LIMITS = [
  ["Change bank data", "Its database login can only read. The database refuses anything else."],
  ["Close or escalate an alert", "It has no tool for that, and the server needs a logged-in investigator."],
  ["Cite proof it never opened", "Code checks that every source is real and that the numbers match."],
  ["Hide its steps", "Every step goes into a log that the website cannot edit or delete."],
];

export function Home({ user }: { user: User | null | undefined }) {
  const { data, error, load } = useData<ExampleRow[]>("/examples");
  return (
    <>
      <Hero user={user} />
      <main className="home">
        <section id="how">
          <h2>How one investigation runs</h2>
          <ol className="steps">
            {STEPS.map(([title, text, icon], i) => (
              <li key={title} className={i === STEPS.length - 1 ? "person" : undefined}>
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  {icon}
                </svg>
                <div>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </div>
              </li>
            ))}
          </ol>
        </section>

        {error && <Problem onRetry={load}>{error.message}</Problem>}
        {data && data.length > 0 && (
          <section>
            <h2>Finished investigations</h2>
            <ul className="examples">
              {data.map((row) => (
                <li key={row.investigation_id}>
                  <Pattern rules={row.rules} />
                  <h3>
                    <a href={`#/example/${row.investigation_id}`}>{row.reason}</a>
                  </h3>
                  <p>{row.summary}</p>
                  <dl>
                    <div>
                      <dt>Agent</dt>
                      <dd>
                        <Outcome value={row.recommendation} />
                      </dd>
                    </div>
                    <div>
                      <dt>Person</dt>
                      <dd>
                        <Outcome value={row.final_outcome} />
                      </dd>
                    </div>
                  </dl>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section className="limits">
          <h2>What the agent is not able to do</h2>
          <dl>
            {LIMITS.map(([title, text]) => (
              <div key={title}>
                <dt>{title}</dt>
                <dd>{text}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section>
          <h2>Test results</h2>
          <Results />
        </section>
        <footer>
          All transactions come from a synthetic IBM dataset. Customer profiles and alerts are also
          synthetic. This is a portfolio project, not a bank system.
        </footer>
      </main>
    </>
  );
}
