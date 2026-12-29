# Data

## Source

"IBM Transactions for Anti Money Laundering (AML)" on Kaggle, HI-Small files. It is synthetic: no real people or banks. Licence: Community Data License Agreement, Sharing, Version 1.0. The files are not in this repository.

## How the sample is chosen

The full file has 5,078,345 transactions, too many for a free database. `pipelines/build_sample.py` does this:

1. Keep 1-10 September 2022 only. After that, 59% of transactions are laundering, against 0.09% before, so the date alone would give away the answer.
2. Take the 261 laundering patterns that start and end inside those dates.
3. Add 4,000 ordinary accounts, chosen by a hash of the account number.
4. Skip accounts with more than 300 transactions.
5. Keep every transaction of the chosen accounts.

| Table | Rows |
| --- | --- |
| Transactions | 201,321 |
| Accounts | 26,812 (5,959 with their full history) |
| Customers | 21,407 |
| Alerts | 683 |

A transaction ID such as `TXN-0000123` is the row number in the original file, so anyone can look it up.

## What is synthetic on top

- **Customer profiles.** Industry, risk rating, years with the bank and expected turnover are generated from the customer ID and the account's own activity. The laundering label is not used.
- **Alerts.** The dataset has none, so three simple rules create them. The label is not used.

| Rule | Raised when, on one day | Alerts | Really suspicious |
| --- | --- | --- | --- |
| Fan-out | Money went to 5 or more accounts | 355 | 181 |
| Pass-through | At least $10,000 came in, and 80-120% of it went out | 149 | 105 |
| Fan-in | Money came from 5 or more accounts | 141 | 55 |
| More than one rule | | 38 | 27 |

An alert counts as really suspicious when its account took part in a labelled laundering transaction.

## Limits

- 1,666 of 2,034 laundering accounts raise no alert.
- 368 of 683 alerts (54%) are suspicious. That is far higher than in a real bank, because the sample was built around complete patterns.
- Dollar amounts use exchange rates taken from the data itself.
- Accounts next to a chosen account have partial history. The agent is told this.
