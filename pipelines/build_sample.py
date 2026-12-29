"""Turn the raw Kaggle files into a small, complete sample.

Run:  uv run python pipelines/build_sample.py

How the sample is chosen
1. Keep 1-10 September 2022 only. Later rows are mostly laundering, so the date
   alone would give away the answer.
2. Take every laundering pattern that starts and ends inside those dates.
3. Add randomly chosen ordinary accounts.
4. Keep ALL transactions of the chosen accounts, so no story has missing pages.

The laundering label is used to choose the sample and to write the answer files.
It is never used to create profiles or alerts.
"""

import csv
import random
import re
from pathlib import Path

import duckdb

RAW = Path("data/raw")
OUT = Path("data/processed")
WINDOW_END = "2022-09-11"
MAX_ACCOUNT_TRANSACTIONS = 300  # leaves out a few giant hub accounts
BACKGROUND_ACCOUNTS = 4000

# Alert rules. Simple on purpose, and documented in docs/DATA.md.
FAN_LIMIT = 5  # different counterparties in one day
PASS_THROUGH_MIN_USD = 10_000
PASS_THROUGH_LOW, PASS_THROUGH_HIGH = 0.8, 1.2

INDUSTRIES = [
    "Wholesale trade", "Retail", "Construction", "Logistics", "Textiles",
    "Food and beverages", "IT services", "Consulting", "Real estate", "Jewellery",
    "Import and export", "Manufacturing",
]  # fmt: skip


def read_patterns(path: Path) -> list[tuple]:
    rows, pattern, number = [], None, 0
    for line in path.read_text().splitlines():
        if line.startswith("BEGIN"):
            number += 1
            pattern = re.match(r"BEGIN LAUNDERING ATTEMPT - ([A-Z-]+)", line).group(1)
        elif line and not line.startswith("END"):
            f = line.split(",")
            source = f"{f[1].lstrip('0')}-{f[2]}"
            target = f"{f[3].lstrip('0')}-{f[4]}"
            rows.append((number, pattern, f[0].replace("/", "-"), source, target, f[7], f[8], f[9]))
    return rows


def synthetic_profile(customer_id: str, observed_monthly_usd: float) -> tuple:
    """Same customer ID, same profile. The laundering label is not an input."""
    rng = random.Random(f"profile-{customer_id}")
    expected = max(500.0, observed_monthly_usd * rng.lognormvariate(0, 0.5))
    rating = rng.choices(["low", "medium", "high"], weights=[70, 25, 5])[0]
    return rng.choice(INDUSTRIES), rating, rng.randint(1, 20), round(expected, 2)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    db = duckdb.connect()
    db.execute(f"""
        CREATE TABLE raw AS
        SELECT
            'TXN-' || lpad(CAST(row_number() OVER () AS VARCHAR), 7, '0') AS txn_id,
            "Timestamp" AS ts,
            ltrim("From Bank", '0') || '-' || "Account" AS from_account,
            ltrim("To Bank", '0') || '-' || "Account_1" AS to_account,
            CAST("Amount Paid" AS DECIMAL(24, 6)) AS amount_paid,
            "Payment Currency" AS currency_paid,
            CAST("Amount Received" AS DECIMAL(24, 6)) AS amount_received,
            "Receiving Currency" AS currency_received,
            "Payment Format" AS payment_format,
            "Is Laundering" = 1 AS is_laundering
        FROM '{RAW / "HI-Small_Trans.csv"}'
    """)

    # Exchange rates come from the data itself: US Dollar payments received in another currency.
    db.execute("""
        CREATE TABLE fx AS
        SELECT currency_received AS currency, median(amount_paid / amount_received) AS usd
        FROM raw
        WHERE currency_paid = 'US Dollar' AND currency_received <> 'US Dollar'
        GROUP BY ALL
        UNION ALL SELECT 'US Dollar', 1
    """)
    db.execute(f"""
        CREATE TABLE txn AS
        SELECT raw.*, CAST(amount_paid * fx.usd AS DECIMAL(24, 2)) AS amount_usd
        FROM raw JOIN fx ON fx.currency = raw.currency_paid
        WHERE ts < '{WINDOW_END}'
    """)

    db.execute("""CREATE TABLE pattern_raw (pattern_id INT, pattern TEXT, ts TIMESTAMP,
        from_account TEXT, to_account TEXT, amount_paid DECIMAL(24, 6), currency_paid TEXT,
        payment_format TEXT)""")
    db.executemany(
        "INSERT INTO pattern_raw VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        read_patterns(RAW / "HI-Small_Patterns.txt"),
    )
    db.execute(f"""
        CREATE TABLE pattern_txn AS
        SELECT DISTINCT ON (txn_id) txn_id, pattern, pattern_id, from_account, to_account
        FROM txn
        JOIN pattern_raw USING
            (ts, from_account, to_account, amount_paid, currency_paid, payment_format)
        WHERE pattern_id IN (
            SELECT pattern_id FROM pattern_raw GROUP BY 1 HAVING max(ts) < '{WINDOW_END}'
        )
        ORDER BY txn_id, pattern_id
    """)
    db.execute("""
        CREATE TABLE activity AS
        SELECT account_id, count(*) AS transactions FROM (
            SELECT from_account AS account_id FROM txn
            UNION ALL
            SELECT to_account FROM txn WHERE to_account <> from_account
        ) GROUP BY 1
    """)
    db.execute(f"""
        CREATE TABLE core AS
        SELECT DISTINCT account_id FROM (
            SELECT from_account AS account_id FROM pattern_txn
            UNION SELECT to_account FROM pattern_txn
        ) JOIN activity USING (account_id)
        WHERE transactions <= {MAX_ACCOUNT_TRANSACTIONS}
        UNION
        SELECT account_id FROM (
            SELECT account_id FROM activity
            WHERE transactions BETWEEN 5 AND {MAX_ACCOUNT_TRANSACTIONS}
            ORDER BY md5('sample-' || account_id) LIMIT {BACKGROUND_ACCOUNTS}
        )
    """)
    db.execute("""
        CREATE TABLE sample AS
        SELECT * FROM txn
        WHERE from_account IN (SELECT account_id FROM core)
            OR to_account IN (SELECT account_id FROM core)
            OR txn_id IN (SELECT txn_id FROM pattern_txn)
    """)

    # Alerts: behaviour only. This query never touches is_laundering.
    db.execute("""
        CREATE TABLE daily AS
        WITH moves AS (
            SELECT from_account AS account_id, to_account AS other, CAST(ts AS DATE) AS day,
                amount_usd, 'out' AS way
            FROM sample WHERE from_account <> to_account
            UNION ALL
            SELECT to_account, from_account, CAST(ts AS DATE), amount_usd, 'in'
            FROM sample WHERE from_account <> to_account
        )
        SELECT account_id, day,
            count(DISTINCT other) FILTER (way = 'out') AS receivers,
            count(DISTINCT other) FILTER (way = 'in') AS senders,
            coalesce(sum(amount_usd) FILTER (way = 'in'), 0) AS in_usd,
            coalesce(sum(amount_usd) FILTER (way = 'out'), 0) AS out_usd
        FROM moves JOIN core USING (account_id)
        GROUP BY ALL
    """)
    db.execute(f"""
        CREATE TABLE hits AS
        SELECT account_id, day, 'FAN_OUT' AS rule,
            'sent money to ' || receivers || ' different accounts in one day' AS reason
        FROM daily WHERE receivers >= {FAN_LIMIT}
        UNION ALL
        SELECT account_id, day, 'FAN_IN',
            'received money from ' || senders || ' different accounts in one day'
        FROM daily WHERE senders >= {FAN_LIMIT}
        UNION ALL
        SELECT account_id, day, 'PASS_THROUGH',
            'sent out ' || CAST(round(100 * out_usd / in_usd) AS INT)
                || '% of the money received on the same day'
        FROM daily
        WHERE in_usd >= {PASS_THROUGH_MIN_USD}
            AND out_usd / in_usd BETWEEN {PASS_THROUGH_LOW} AND {PASS_THROUGH_HIGH}
    """)
    db.execute("""
        CREATE TABLE alerts AS
        WITH first_hit AS (
            SELECT DISTINCT ON (account_id, rule) * FROM hits ORDER BY account_id, rule, day
        )
        SELECT
            'ALERT-' || lpad(CAST(row_number() OVER (ORDER BY md5('alert-' || account_id))
                AS VARCHAR), 4, '0') AS alert_id,
            account_id, min(day) AS alert_date, list(rule ORDER BY rule) AS rules,
            'Account ' || string_agg(reason, '; it also ' ORDER BY rule) AS reason
        FROM first_hit GROUP BY account_id
    """)

    db.execute(f"""
        CREATE TABLE owners AS
        SELECT DISTINCT ON (account_id)
            CAST("Bank ID" AS VARCHAR) || '-' || "Account Number" AS account_id,
            "Bank Name" AS bank_name, "Entity ID" AS customer_id, "Entity Name" AS name
        FROM '{RAW / "HI-Small_accounts.csv"}' ORDER BY account_id
    """)
    db.execute("""
        CREATE TABLE used AS
        SELECT from_account AS account_id FROM sample UNION SELECT to_account FROM sample
    """)
    missing = db.sql("SELECT count(*) FROM used ANTI JOIN owners USING (account_id)").fetchall()
    if missing[0][0]:
        raise SystemExit(f"{missing[0][0]} accounts have no owner. Is the accounts file damaged?")

    customers = db.sql("""
        WITH volume AS (
            SELECT account_id, sum(amount_usd) AS usd FROM (
                SELECT from_account AS account_id, amount_usd FROM sample
                UNION ALL SELECT to_account, amount_usd FROM sample
                WHERE from_account <> to_account
            ) GROUP BY 1
        )
        SELECT customer_id, any_value(name), sum(usd) / 2 / 10 * 30
        FROM used JOIN owners USING (account_id) JOIN volume USING (account_id)
        GROUP BY 1 ORDER BY 1
    """).fetchall()
    with open(OUT / "customers.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["customer_id", "name", "entity_type", "industry", "risk_rating",
                         "relationship_years", "expected_monthly_turnover_usd"])  # fmt: skip
        for customer_id, name, monthly in customers:
            entity_type = name.split(" #")[0]
            writer.writerow([customer_id, name, entity_type,
                             *synthetic_profile(customer_id, float(monthly))])  # fmt: skip

    outputs = {
        "accounts": """SELECT account_id, bank_name, customer_id,
            account_id IN (SELECT account_id FROM core) AS has_full_history
            FROM used JOIN owners USING (account_id) ORDER BY 1""",
        "transactions": """SELECT txn_id, ts, from_account, to_account, amount_paid,
            currency_paid, amount_received, currency_received, amount_usd, payment_format
            FROM sample ORDER BY 1""",
        "alerts": """SELECT alert_id, account_id, alert_date,
            '{' || array_to_string(rules, ',') || '}' AS rules, reason
            FROM alerts ORDER BY 1""",
        "transaction_labels": """SELECT txn_id, is_laundering, pattern
            FROM sample LEFT JOIN pattern_txn USING (txn_id) ORDER BY 1""",
        "alert_truth": """SELECT alert_id,
            account_id IN (
                SELECT from_account FROM sample WHERE is_laundering
                UNION SELECT to_account FROM sample WHERE is_laundering
            ) AS is_suspicious,
            CASE WHEN substr(md5('split-' || alert_id), 1, 1) < '8' THEN 'dev' ELSE 'test' END
                AS split
            FROM alerts ORDER BY 1""",
        "sample_facts": """
            WITH guilty AS (
                SELECT from_account AS account_id FROM sample WHERE is_laundering
                UNION SELECT to_account FROM sample WHERE is_laundering
            )
            SELECT 'laundering_accounts_with_full_history' AS fact, count(*) AS value
            FROM core JOIN guilty USING (account_id)
            UNION ALL
            SELECT 'laundering_accounts_without_alert', count(*)
            FROM core JOIN guilty USING (account_id) ANTI JOIN alerts USING (account_id)
            UNION ALL SELECT 'complete_patterns', count(DISTINCT pattern_id) FROM pattern_txn
            UNION ALL SELECT 'accounts_with_full_history', count(*) FROM core""",
    }
    for name, query in outputs.items():
        db.execute(f"COPY ({query}) TO '{OUT / name}.csv' (HEADER)")

    print("Sample written to data/processed")
    for name in ["customers", *outputs]:
        count = db.sql(f"SELECT count(*) FROM '{OUT / name}.csv'").fetchall()[0][0]
        print(f"  {name}: {count:,} rows")
    print("Facts:", db.sql(f"SELECT * FROM '{OUT}/sample_facts.csv' ORDER BY 1").fetchall())
    print("Alerts by rule and answer (for the evaluator only):")
    for row in db.sql("""
        SELECT rules, count(*), count(*) FILTER (is_suspicious)
        FROM alerts JOIN (SELECT * FROM 'data/processed/alert_truth.csv') USING (alert_id)
        GROUP BY 1 ORDER BY 2 DESC
    """).fetchall():
        print("  ", row)


if __name__ == "__main__":
    main()
