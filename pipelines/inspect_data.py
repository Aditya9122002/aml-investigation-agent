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

# 4. Look for missing values in every column
print("\nMissing values:")
for column in columns:
    name = column[0]
    missing = duckdb.sql(
        f"""SELECT count(*) FROM '{TRANSACTIONS}' WHERE "{name}" IS NULL"""
    ).fetchall()
    print(name, "->", missing[0][0])

# 5. Look for rows that are exactly the same
duplicate_query = f"""
    SELECT count(*) AS repeated_groups, sum(copies - 1) AS extra_rows
    FROM (
        SELECT *, count(*) AS copies
        FROM '{TRANSACTIONS}'
        GROUP BY ALL
        HAVING count(*) > 1
    )
"""
result = duckdb.sql(duplicate_query).fetchall()
print("\nRepeated groups:", result[0][0])
print("Extra rows:", result[0][1])

# 6. Count transactions where the sender and receiver are the same account
self_query = f"""
    SELECT count(*)
    FROM '{TRANSACTIONS}'
    WHERE "From Bank" = "To Bank"
        AND "Account" = "Account_1"
"""
result = duckdb.sql(self_query).fetchall()
print("\nSame sender and receiver:", result[0][0])
