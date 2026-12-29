import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import {
  type AlertDetail,
  type AlertPage,
  type ApiError,
  api,
  type Investigation,
  money,
  RULE_NAMES,
  type User,
} from "./api";
import { AuditTrail, CaseFile, Outcome, outcomeWord } from "./CaseFile";
import { Home } from "./Home";
import { Loading, Page, Pattern, Problem, useData } from "./ui";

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

/** The top of every case: what happened, and the facts known before the agent starts. */
function CaseHead({ back, rules, title, facts }: { back: ReactNode; rules: string[]; title: string; facts: [string, string][] }) {
  return (
    <>
      {back}
      <div className="case-head">
        <Pattern rules={rules} />
        <h1>{title}</h1>
      </div>
      <dl className="facts">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

function Example({ id }: { id: string }) {
  const { data, error, load } = useData<Investigation>(`/examples/${id}`);
  const back = (
    <a className="back" href="#/">
      Home
    </a>
  );
  if (!data) {
    return <Page band={back}>{error ? <Problem onRetry={load}>{error.message}</Problem> : <Loading />}</Page>;
  }
  const facts: [string, string][] = [
    ["Alert", data.alert_id],
    ["Date", data.alert_date],
    ["Account", data.account_id],
    ["Customer", data.customer_name],
    ["This page", "A saved real run"],
  ];
  return (
    <Page lift band={<CaseHead back={back} rules={data.rules} title={data.reason} facts={facts} />}>
      <CaseFile data={data} />
    </Page>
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
    <main className="band login">
      <div>
        <h1>Log in to investigate</h1>
        <p>
          Investigators start the agent and make the final decision. You do not need an account to see{" "}
          <a href="#/">what the agent does</a>.
        </p>
      </div>
      <form onSubmit={submit}>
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
    </main>
  );
}

const STATE: Record<string, string> = {
  running: "Agent working",
  awaiting_review: "Needs your decision",
  failed: "Last run failed",
};

const STATUSES = [
  ["open", "Open"],
  ["escalated", "Escalated"],
  ["closed", "Closed"],
  ["", "All"],
] as const;

function Alerts() {
  const [status, setStatus] = useState("open");
  const [rule, setRule] = useState("");
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ page: String(page) });
  if (status) query.set("status", status);
  if (rule) query.set("rule", rule);
  const { data, error, load } = useData<AlertPage>(`/alerts?${query}`);
  // Keep the last counts, so the tabs do not flicker while another page loads.
  const [counts, setCounts] = useState<AlertPage["counts"]>();
  useEffect(() => {
    if (data?.counts) setCounts(data.counts);
  }, [data]);
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const waiting = counts?.waiting ?? 0;
  return (
    <Page
      lift
      band={
        <>
          <h1>Alerts</h1>
          <p className="lead">
            {!counts
              ? "Pick an alert to see what the agent found."
              : waiting === 0
                ? "No report is waiting for a decision. Pick an open alert to investigate."
                : `${waiting} ${waiting === 1 ? "report is" : "reports are"} waiting for a decision. ${waiting === 1 ? "It is" : "They are"} at the top of the list.`}
          </p>
        </>
      }
    >
      <section className="queue">
        <div className="filters">
          <div className="tabs" role="group" aria-label="Status">
            {STATUSES.map(([value, name]) => (
              <button
                key={value}
                type="button"
                aria-pressed={status === value}
                onClick={() => (setStatus(value), setPage(1))}
              >
                {name}
                {counts && <small>{counts[value || "total"].toLocaleString("en-US")}</small>}
              </button>
            ))}
          </div>
          <label>
            <span className="hidden">Alert type</span>
            <select value={rule} onChange={(e) => (setRule(e.target.value), setPage(1))}>
              <option value="">Every alert type</option>
              {Object.entries(RULE_NAMES).map(([value, name]) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {error && <Problem onRetry={load}>{error.message}</Problem>}
        {!data && !error && <Loading />}
        {data?.alerts.length === 0 && <p className="quiet loading">No alerts match these filters.</p>}
        {data && data.alerts.length > 0 && (
          <>
            <table className="alerts">
              <thead>
                <tr>
                  <th>What happened</th>
                  <th>Alert</th>
                  <th>Customer</th>
                  <th>Date</th>
                  <th>Progress</th>
                </tr>
              </thead>
              <tbody>
                {data.alerts.map((a) => (
                  <tr key={a.alert_id}>
                    <td>
                      <Pattern rules={a.rules} />
                      <a href={`#/alerts/${a.alert_id}`}>{a.reason}</a>
                    </td>
                    <td className="id">{a.alert_id}</td>
                    <td>{a.customer_name}</td>
                    <td className="date">{a.alert_date}</td>
                    <td>
                      {a.status !== "open" ? (
                        <Outcome value={a.status === "closed" ? "CLOSE" : "ESCALATE"} />
                      ) : (
                        <span className={`state ${a.investigation_status ?? ""}`}>
                          {STATE[a.investigation_status ?? ""] ?? "Not started"}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <nav className="pages" aria-label="Pages">
              <span className="quiet">
                Page {page} of {pages}
              </span>
              <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
                Previous
              </button>
              <button disabled={page >= pages} onClick={() => setPage(page + 1)}>
                Next
              </button>
            </nav>
          </>
        )}
      </section>
    </Page>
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
      <div>
        <h2>Your decision</h2>
        <p>The agent cannot close or escalate this alert. Your choice is final and is recorded.</p>
      </div>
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

  const back = (
    <a className="back" href="#/alerts">
      All alerts
    </a>
  );
  if (!data) {
    return <Page band={back}>{error ? <Problem onRetry={load}>{error.message}</Problem> : <Loading />}</Page>;
  }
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

  const facts: [string, string][] = [
    ["Alert", alert.alert_id],
    ["Date", alert.alert_date],
    ["Account", alert.account_id],
    ["Bank", alert.bank_name],
    ["Customer", `${alert.customer_name}, ${alert.industry}`],
    ["Risk rating", alert.risk_rating],
    ["Expected per month, all accounts", money(alert.expected_monthly_turnover_usd)],
  ];
  return (
    <Page lift band={<CaseHead back={back} rules={alert.rules} title={alert.reason} facts={facts} />}>
      {error && <Problem>{error.message}</Problem>}
      {problem && <Problem>{problem}</Problem>}
      {!working && status === "failed" && (
        <Problem>The last run stopped: {investigation!.error} You can start it again.</Problem>
      )}

      {working && (
        <section className="card working" aria-live="polite">
          <h2>The agent is investigating</h2>
          <p className="quiet">This usually takes a minute or two. You can leave this page and come back.</p>
          {status === "running" && <AuditTrail lines={investigation!.audit} />}
        </section>
      )}
      {!working && (!investigation || status === "failed") && (
        <section className="card start">
          <div>
            <h2>{investigation ? "Try this alert again" : "Nobody has investigated this alert yet"}</h2>
            <p className="quiet">
              The agent reads the account, follows the money and looks up RBI rules. It takes a minute or
              two. The decision stays with a person.
            </p>
          </div>
          {canAct && alert.status === "open" && (
            <button className="primary" onClick={start}>
              Start investigation
            </button>
          )}
        </section>
      )}
      {!working && investigation?.report && (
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
    </Page>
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
  else if (page === "alerts" && !user) content = <Page band={<h1>Alerts</h1>}><Loading /></Page>;
  else if (page === "alerts" && id) content = <Case key={id} id={id} user={user!} />;
  else if (page === "alerts") content = <Alerts />;
  else content = <Home user={user} />;

  return (
    <>
      <nav className="top" aria-label="Main">
        <a className="brand" href="#/">
          <img src="/icon.svg" alt="" width="26" height="26" />
          AML Investigation Agent
        </a>
        <div>
          {user && (
            <a href="#/alerts" aria-current={page === "alerts" ? "page" : undefined}>
              Alerts
            </a>
          )}
          {user && <span>{user.username}</span>}
          {user ? (
            <button onClick={logout}>Log out</button>
          ) : (
            user === null && <a href="#/login">Log in</a>
          )}
        </div>
      </nav>
      {content}
    </>
  );
}
