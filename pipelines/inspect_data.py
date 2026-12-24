import duckdb

TRANSACTIONS = "data/raw/HI-Small_Trans.csv"

# 1. Show each column and its type
columns = duckdb.sql(f"DESCRIBE SELECT * FROM '{TRANSACTIONS}'").fetchall()
for column in columns:
    print(column[0], "->", column[1])

# 2. Count the rows
rows = duckdb.sql(f"SELECT count(*) FROM '{TRANSACTIONS}'").fetchall()
print("Total rows:", rows[0][0])

ACCOUNTS = "data/raw/HI-Small_accounts.csv"

# 3. Check that every account in the transactions exists in the accounts file
match_query = f"""
    WITH used AS (
        SELECT "From Bank" AS bank, "Account" AS account FROM '{TRANSACTIONS}'
        UNION
        SELECT "To Bank" AS bank, "Account_1" AS account FROM '{TRANSACTIONS}'
    ),
    known AS (
        SELECT DISTINCT CAST("Bank ID" AS VARCHAR) AS bank, "Account Number" AS account
        FROM '{ACCOUNTS}'
    )
    SELECT count(*) AS used_accounts, count(known.account) AS matched
    FROM used
    LEFT JOIN known
        ON used.account = known.account
        AND ltrim(used.bank, '0') = known.bank
"""
result = duckdb.sql(match_query).fetchall()
print("Accounts used:", result[0][0])
print("Accounts matched:", result[0][1])