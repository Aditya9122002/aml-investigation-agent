"""Simple rules, scored on the test alerts. The agent has to beat these.

Run:  uv run python -m evals.baseline

The rule baseline learns one thing from the dev alerts: for each alert type, are most of them
suspicious? It then gives every test alert of that type the same answer.
"""

import os
from collections import defaultdict

import psycopg
from dotenv import load_dotenv

from evals.scoring import save, score

ALERTS = """SELECT alert_id, array_to_string(rules, '+'), is_suspicious, split
    FROM bank.alerts JOIN evaluation.alert_truth USING (alert_id) ORDER BY alert_id"""


def learn_rules(rows: list[tuple]) -> dict[str, bool]:
    votes = defaultdict(list)
    for _, rules, truth, split in rows:
        if split == "dev":
            votes[rules].append(truth)
    return {rules: sum(truths) * 2 > len(truths) for rules, truths in votes.items()}


def main() -> None:
    load_dotenv(".env")
    with psycopg.connect(os.environ["DATABASE_ADMIN_URL"]) as conn:
        rows = conn.execute(ALERTS).fetchall()
        facts = dict(conn.execute("SELECT fact, value FROM evaluation.sample_facts").fetchall())
    decide = learn_rules(rows)
    test = [row for row in rows if row[3] == "test"]
    results = {
        # An alert type never seen in dev is escalated, the careful choice.
        "simple_rules": score([(truth, decide.get(rules, True)) for _, rules, truth, _ in test]),
        "escalate_everything": score([(truth, True) for _, _, truth, _ in test]),
        "rules_learned_on_dev": decide,
        "laundering_accounts": facts["laundering_accounts_with_full_history"],
        "laundering_accounts_without_alert": facts["laundering_accounts_without_alert"],
    }
    save("baseline", results)
    for name in ("simple_rules", "escalate_everything"):
        print(name, results[name])
    print("Learned:", decide)
    print(
        f"{results['laundering_accounts_without_alert']} of {results['laundering_accounts']}"
        " laundering accounts never raised an alert, so no agent could catch them."
    )


if __name__ == "__main__":
    main()
