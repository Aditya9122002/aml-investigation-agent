import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import {
  type AlertDetail,
  type AlertRow,
  ApiError,
  api,
  type ExampleRow,
  type Investigation,
  type Metrics,
  money,
  percent,
  RULE_NAMES,
  type Score,
  type User,
} from "./api";
import { AuditTrail, CaseFile, Outcome, outcomeWord } from "./CaseFile";

function useRoute() {
  const read = () => window.location.hash.replace(/^#\/?/, "").split("/");
  const [route, setRoute] = useState(read);
  useEffect(() => {
    const update = () => {
      setRoute(read());
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}

function useData<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const load = useCallback(async () => {
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e) {
      setError(e as ApiError);
    }
  }, [path]);
  useEffect(() => {
    setData(null);
    void load();
  }, [load]);
  return { data, error, load, setData };
}

const Problem = ({ children }: { children: ReactNode }) => (
  <p className="problem" role="alert">
    {children}
  </p>
);

const Loading = () => <p className="quiet">Loading…</p>;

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
  const { data, error } = useData<Metrics>("/metrics");
  if (error) return <Problem>{error.message}</Problem>;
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

function Home() {
  const { data, error } = useData<ExampleRow[]>("/examples");
  return (
    <>
      <header className="intro">
        <h1>AI does the research. A person decides.</h1>
        <p>
          This agent investigates money-laundering alerts. It reads the customer’s transactions,
          follows the money between accounts, looks up RBI rules, and writes a report in which every
          claim links to its proof. Then it stops and waits for an investigator.
        </p>
      </header>
      <section>
        <h2>Finished investigations</h2>
        {error && <Problem>{error.message}</Problem>}
        {!data && !error && <Loading />}
        {data?.length === 0 && (
          <p className="quiet">
            No investigation has been published yet. An investigator can publish one after deciding it.
          </p>
        )}
        <div className="examples">
          {data?.map((row) => (
            <a key={row.investigation_id} href={`#/example/${row.investigation_id}`}>
              <h3>{row.reason}</h3>
              <p>{row.summary}</p>
              <p className="pair">
                <span>
                  Agent: <Outcome value={row.recommendation} />
                </span>
                <span>
                  Person: <Outcome value={row.final_outcome} />
                </span>
              </p>
            </a>
          ))}
        </div>
      </section>
      <section>
        <h2>Test results</h2>
        <Results />
      </section>
      <footer>
        All transactions come from a synthetic IBM dataset. Customer profiles and alerts are also
        synthetic. This is a portfolio project, not a bank system.
      </footer>
    </>
  );
}

function Example({ id }: { id: string }) {
  const { data, error } = useData<Investigation>(`/examples/${id}`);
  if (error) return <Problem>{error.message}</Problem>;
  if (!data) return <Loading />;
  return (
    <>
      <a className="back" href="#/">
        All examples
      </a>
      <h1>{data.reason}</h1>
      <p className="quiet">
        Saved example of a real run · {data.customer_name} · {data.account_id} · Alert on{" "}
        {data.alert_date}
      </p>
      <CaseFile data={data} />
    </>
  );
}

function Login({ onDone }: { onDone: (user: User) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      onDone(await api<User>("/auth/login", Object.fromEntries(form)));
      window.location.hash = "#/alerts";
    } catch (e) {
      setError((e as ApiError).message);
      setBusy(false);
    }
  }
  return (
    <form className="login" onSubmit={submit}>
      <h1>Log in</h1>
      <label>
        Username
        <input name="username" autoComplete="username" required maxLength={60} />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      {error && <Problem>{error}</Problem>}
      <button className="primary" disabled={busy}>
        {busy ? "Logging in…" : "Log in"}
      </button>
    </form>
  );
}

const STATE: Record<string, string> = {
  running: "Agent working",
  awaiting_review: "Needs your decision",
  failed: "Last run failed",
};

function Alerts() {
  const [status, setStatus] = useState("open");
  const [rule, setRule] = useState("");
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ page: String(page) });
  if (status) query.set("status", status);
  if (rule) query.set("rule", rule);
  const { data, error } = useData<{ alerts: AlertRow[]; total: number; page_size: number }>(
    `/alerts?${query}`,
  );
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  return (
    <>
      <h1>Alerts</h1>
      <div className="filters">
        <label>
          Status
          <select value={status} onChange={(e) => (setStatus(e.target.value), setPage(1))}>
            <option value="open">Open</option>
            <option value="escalated">Escalated</option>
            <option value="closed">Closed</option>
            <option value="">All</option>
          </select>
        </label>
        <label>
          Raised by
          <select value={rule} onChange={(e) => (setRule(e.target.value), setPage(1))}>
            <option value="">Any rule</option>
            {Object.entries(RULE_NAMES).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
        </label>
        {data && <p className="quiet">{data.total.toLocaleString("en-US")} alerts</p>}
      </div>
      {error && <Problem>{error.message}</Problem>}
      {!data && !error && <Loading />}
      {data?.alerts.length === 0 && <p className="quiet">No alerts match these filters.</p>}
      {data && data.alerts.length > 0 && (
        <>
          <div className="scroll">
            <table className="alerts">
              <thead>
                <tr>
                  <th>Alert</th>
                  <th>What happened</th>
                  <th>Customer</th>
                  <th>Date</th>
                  <th>Progress</th>
                </tr>
              </thead>
              <tbody>
                {data.alerts.map((a) => (
                  <tr key={a.alert_id}>
                    <td>
                      <a href={`#/alerts/${a.alert_id}`}>{a.alert_id}</a>
                    </td>
                    <td>{a.reason}</td>
                    <td>{a.customer_name}</td>
                    <td className="date">{a.alert_date}</td>
                    <td>
                      {a.status !== "open" ? (
                        <Outcome value={a.status === "closed" ? "CLOSE" : "ESCALATE"} />
                      ) : (
                        <span className={a.investigation_status === "awaiting_review" ? "todo" : "quiet"}>
                          {STATE[a.investigation_status ?? ""] ?? "Not started"}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <nav className="pages" aria-label="Pages">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            <span>
              Page {page} of {pages}
            </span>
            <button disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Next
            </button>
          </nav>
        </>
      )}
    </>
  );
}

function DecisionForm({ data, onDone }: { data: Investigation; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const advice = data.recommendation!;
  const other = advice === "CLOSE" ? "ESCALATE" : "CLOSE";
  async function send(action: "approve" | "reject") {
    setBusy(true);
    setError("");
    try {
      await api(`/investigations/${data.investigation_id}/decision`, { action, note });
      onDone();
    } catch (e) {
      setError((e as ApiError).message);
      setBusy(false);
    }
  }
  return (
    <section className="decision">
      <h2>Your decision</h2>
      <p>The agent cannot close or escalate this alert. Your choice is final and is recorded.</p>
      <label>
        Note (needed if you disagree)
        <textarea value={note} maxLength={1000} rows={2} onChange={(e) => setNote(e.target.value)} />
      </label>
      {error && <Problem>{error}</Problem>}
      <div className="buttons">
        <button className="primary" disabled={busy} onClick={() => send("approve")}>
          Agree and {outcomeWord(advice).toLowerCase()}
        </button>
        <button disabled={busy || note.trim().length < 5} onClick={() => send("reject")}>
          Disagree and {outcomeWord(other).toLowerCase()}
        </button>
      </div>
    </section>
  );
}

function Case({ id, user }: { id: string; user: User }) {
  const { data, error, load } = useData<{ alert: AlertDetail; investigation: Investigation | null }>(
    `/alerts/${id}`,
  );
  const [running, setRunning] = useState(false);
  const [problem, setProblem] = useState("");
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const status = data?.investigation?.status;
  const working = running || status === "running";
  // Show each step while the agent works.
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => void load(), 2500);
    return () => clearInterval(timer);
  }, [working, load]);

  if (!data) return error ? <Problem>{error.message}</Problem> : <Loading />;
  const { alert, investigation } = data;
  const canAct = user.role === "investigator";
  const decided = status === "approved" || status === "rejected";

  async function start() {
    setRunning(true);
    setProblem("");
    try {
      await api(`/alerts/${id}/investigate`, {});
    } catch (e) {
      if (mounted.current) setProblem((e as ApiError).message);
    }
    if (!mounted.current) return;
    await load();
    setRunning(false);
  }

  async function publish(value: boolean) {
    setProblem("");
    try {
      await api(`/investigations/${investigation!.investigation_id}/example`, { is_example: value });
      await load();
    } catch (e) {
      setProblem((e as ApiError).message);
    }
  }

  return (
    <>
      <a className="back" href="#/alerts">
        All alerts
      </a>
      <h1>{alert.reason}</h1>
      <dl className="facts">
        {(
          [
            ["Alert", `${alert.alert_id}, ${alert.alert_date}`],
            ["Account", `${alert.account_id} at ${alert.bank_name}`],
            ["Customer", alert.customer_name],
            ["Industry", alert.industry],
            ["Risk rating", alert.risk_rating],
            ["Expected monthly turnover", money(alert.expected_monthly_turnover_usd)],
          ] as const
        ).map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {error && <Problem>{error.message}</Problem>}
      {problem && <Problem>{problem}</Problem>}

      {working && (
        <section aria-live="polite">
          <h2>The agent is investigating</h2>
          <p className="quiet">This usually takes a minute or two. You can leave this page and come back.</p>
          {status === "running" && <AuditTrail lines={investigation!.audit} />}
        </section>
      )}
      {!working && status === "failed" && (
        <Problem>The last run stopped: {investigation!.error} You can start it again.</Problem>
      )}
      {!working && (!investigation || status === "failed") && canAct && alert.status === "open" && (
        <button className="primary" onClick={start}>
          Start investigation
        </button>
      )}
      {!working && !investigation && !canAct && (
        <p className="quiet">Nobody has investigated this alert yet.</p>
      )}
      {investigation?.report && (
        <CaseFile data={investigation}>
          {status === "awaiting_review" && canAct && (
            <DecisionForm data={investigation} onDone={() => void load()} />
          )}
        </CaseFile>
      )}
      {decided && canAct && (
        <button onClick={() => publish(!investigation!.is_example)}>
          {investigation!.is_example ? "Remove from public examples" : "Show as a public example"}
        </button>
      )}
    </>
  );
}

export function App() {
  const [page, id] = useRoute();
  const [user, setUser] = useState<User | null | undefined>(undefined);
  useEffect(() => {
    api<User>("/me").then(setUser, () => setUser(null));
  }, []);

  async function logout() {
    await api("/auth/logout", {}).catch(() => undefined);
    setUser(null);
    window.location.hash = "#/";
  }

  let content: ReactNode;
  if (page === "example" && id) content = <Example key={id} id={id} />;
  else if (page === "login" || (page === "alerts" && user === null)) content = <Login onDone={setUser} />;
  else if (page === "alerts" && !user) content = <Loading />;
  else if (page === "alerts" && id) content = <Case key={id} id={id} user={user!} />;
  else if (page === "alerts") content = <Alerts />;
  else content = <Home />;

  return (
    <>
      <nav className="top">
        <a className="brand" href="#/">
          AML Investigation Agent
        </a>
        <div>
          {user && <a href="#/alerts">Alerts</a>}
          {user && <span className="quiet">{user.username}</span>}
          {user ? (
            <button onClick={logout}>Log out</button>
          ) : (
            user === null && <a href="#/login">Log in</a>
          )}
        </div>
      </nav>
      <main>{content}</main>
    </>
  );
}
