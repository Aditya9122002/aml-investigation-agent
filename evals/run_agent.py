"""Run the agent on test alerts and compare it with the baseline on the same alerts.

Run:  uv run python -m evals.run_agent --alerts 40

Every finished alert is saved at once, so you can stop, wait for tomorrow's free Groq limit and
run the same command again. It continues where it stopped. Results made with a different model,
prompt or tool are kept apart, and never mixed.

No score is shown before every alert is done. Looking early tempts you to stop, or to change the
prompt, when the number happens to look good.
"""

import argparse
import hashlib
import json
import os
import statistics
import time
from pathlib import Path

import psycopg
from aml_agent import agent, alert_rules, money_flow, report, service, tools
from aml_agent.llm import GroqLLM, LLMError
from aml_agent.report import Report, check_report
from dotenv import load_dotenv
from psycopg.rows import dict_row

from evals.baseline import ALERTS, learn_rules
from evals.scoring import interval, save, score

RUNS = Path("evals/runs")
# US dollars per million tokens (input, output), from console.groq.com/docs/models, Dec 2026.
PRICES = {"openai/gpt-oss-120b": (0.33, 0.71), "openai/gpt-oss-20b": (0.17, 0.36)}


def version(model: str) -> str:
    """Changes when the model or any code that shapes a report changes."""
    code = (agent, alert_rules, money_flow, report, tools)
    parts = [model, *(Path(module.__file__).read_text(encoding="utf-8") for module in code)]
    return hashlib.sha256("".join(parts).encode()).hexdigest()[:10]


def investigate(alert: dict) -> dict:
    llm, first_try = GroqLLM(time_budget=600), []

    def audit(event: str, details: dict) -> None:
        if event == "citations_checked":
            first_try.append(details)

    started = time.monotonic()
    graph = agent.build_graph(llm, service.agent_db, service.flow_for, audit)
    # Without a checkpointer the graph cannot pause, so stop just before the human step.
    state = graph.invoke({"alert": alert}, interrupt_before=["human_review"])
    result = Report.model_validate(state["report"])
    return {
        "alert_id": alert["alert_id"],
        "recommendation": result.recommendation,
        "confidence": result.confidence,
        "claims_first_draft": first_try[0]["claims"],
        "problems_first_draft": first_try[0]["problems"],
        "problems_final": len(check_report(result, state["evidence"])),
        "removed_claims": state["removed_claims"],
        "steps": state["steps"],
        "seconds": round(time.monotonic() - started, 1),
        "waited_seconds": round(llm.usage.waited_seconds, 1),
        "input_tokens": llm.usage.input_tokens,
        "output_tokens": llm.usage.output_tokens,
    }


def summarise(runs: list[dict], truth: dict, rules: dict, decide: dict, model: str) -> dict:
    pairs = [(truth[r["alert_id"]], r["recommendation"] == "ESCALATE") for r in runs]
    baseline = [(truth[r["alert_id"]], decide.get(rules[r["alert_id"]], True)) for r in runs]
    price_in, price_out = PRICES.get(model, (None, None))
    tokens_in = statistics.mean(r["input_tokens"] for r in runs)
    tokens_out = statistics.mean(r["output_tokens"] for r in runs)
    clean = sum(r["problems_first_draft"] == 0 for r in runs)
    return {
        "model": model,
        "agent": score(pairs),
        "simple_rules_same_alerts": score(baseline),
        "reports_with_valid_citations_first_draft": round(clean / len(runs), 3),
        "reports_with_valid_citations_first_draft_95": interval(clean, len(runs)),
        "reports_with_problems_after_checks": sum(r["problems_final"] > 0 for r in runs),
        "median_seconds_without_waiting": round(
            statistics.median(r["seconds"] - r["waited_seconds"] for r in runs), 1
        ),
        "mean_input_tokens": round(tokens_in),
        "mean_output_tokens": round(tokens_out),
        "mean_cost_usd_at_paid_prices": round(
            (tokens_in * price_in + tokens_out * price_out) / 1e6, 5
        )
        if price_in
        else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alerts", type=int, default=40)
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    parser.add_argument("--at-most", type=int, default=1000, help="new alerts to run this time")
    args = parser.parse_args()
    # Always PostgreSQL: both engines give the same answers (tests/test_money_flow.py), but Neo4j
    # can pause between days, and one test should not mix two engines.
    os.environ["NEO4J_URI"] = ""
    load_dotenv(".env")
    model = service.get_settings().groq_model
    with psycopg.connect(os.environ["DATABASE_ADMIN_URL"], row_factory=dict_row) as conn:
        with conn.cursor(row_factory=psycopg.rows.tuple_row) as cursor:
            rows = cursor.execute(ALERTS).fetchall()
        alerts = {a["alert_id"]: a for a in conn.execute("SELECT * FROM bank.alerts").fetchall()}
    truth, rules = {r[0]: r[2] for r in rows}, {r[0]: r[1] for r in rows}
    # A fixed order that has nothing to do with the answers.
    chosen = sorted(
        (r[0] for r in rows if r[3] == args.split),
        key=lambda a: hashlib.md5(f"eval-{a}".encode()).hexdigest(),
    )[: args.alerts]

    RUNS.mkdir(exist_ok=True)
    path = RUNS / f"{args.split}-{version(model)}.jsonl"
    done = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    finished = {run["alert_id"] for run in done}
    started_with = len(done)
    for number, alert_id in enumerate(chosen, start=1):
        if alert_id in finished:
            continue
        if len(done) - started_with >= args.at_most:
            break
        try:
            run = investigate(alerts[alert_id])
        except LLMError as error:
            print(f"Stopped at alert {number}: {error}\nRun the same command later to continue.")
            break
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(run) + "\n")
        done.append(run)
        print(f"{number}/{len(chosen)} {alert_id}: done in {run['seconds']}s", flush=True)

    runs = [run for run in done if run["alert_id"] in chosen]
    if len(runs) < len(chosen):
        print(f"{len(runs)} of {len(chosen)} alerts done. No score until all are done.")
        return
    result = summarise(runs, truth, rules, learn_rules(rows), model)
    print(json.dumps(result, indent=2))
    if args.split == "test":
        save("agent", result)
        print("Saved to backend/results/metrics.json")


if __name__ == "__main__":
    main()
