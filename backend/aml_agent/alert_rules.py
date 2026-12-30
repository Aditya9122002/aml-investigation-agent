"""The bank's own simple alert rules, and the days on which they fired for one account.

pipelines/build_sample.py creates the alerts with these limits. They use behaviour only, never
the laundering label.
"""

FAN_LIMIT = 5  # different counterparties in one day
PASS_THROUGH_MIN_USD = 10_000
PASS_THROUGH_LOW, PASS_THROUGH_HIGH = 0.8, 1.2

# One alert can hold two rules that fired on different days, so each rule needs its own day.
RULE_DAYS = f"""
    WITH daily AS (
        SELECT ts::date AS day,
            count(DISTINCT to_account) FILTER (WHERE from_account = %(id)s) AS receivers,
            count(DISTINCT from_account) FILTER (WHERE to_account = %(id)s) AS senders,
            coalesce(sum(amount_usd) FILTER (WHERE to_account = %(id)s), 0) AS in_usd,
            coalesce(sum(amount_usd) FILTER (WHERE from_account = %(id)s), 0) AS out_usd
        FROM bank.transactions
        WHERE (from_account = %(id)s OR to_account = %(id)s) AND from_account <> to_account
        GROUP BY 1
    )
    SELECT min(day) FILTER (WHERE receivers >= {FAN_LIMIT}) AS "FAN_OUT",
        min(day) FILTER (WHERE senders >= {FAN_LIMIT}) AS "FAN_IN",
        min(day) FILTER (WHERE in_usd >= {PASS_THROUGH_MIN_USD}
            AND out_usd BETWEEN {PASS_THROUGH_LOW} * in_usd AND {PASS_THROUGH_HIGH} * in_usd)
            AS "PASS_THROUGH"
    FROM daily
"""  # noqa: S608
