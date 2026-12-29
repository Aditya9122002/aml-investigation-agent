-- Three separate areas:
--   bank        what the agent may read
--   app         investigations, users and the audit log
--   evaluation  the laundering answers. No application role can open it.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE SCHEMA IF NOT EXISTS bank;
CREATE SCHEMA IF NOT EXISTS app;
CREATE SCHEMA IF NOT EXISTS evaluation;

CREATE TABLE IF NOT EXISTS bank.customers (
    customer_id text PRIMARY KEY,
    name text NOT NULL,
    entity_type text NOT NULL,
    -- Synthetic profile fields. They are generated without the laundering label.
    industry text NOT NULL,
    risk_rating text NOT NULL CHECK (risk_rating IN ('low', 'medium', 'high')),
    relationship_years integer NOT NULL,
    expected_monthly_turnover_usd numeric(20, 2) NOT NULL,
    profile_is_synthetic boolean NOT NULL DEFAULT true CHECK (profile_is_synthetic)
);

CREATE TABLE IF NOT EXISTS bank.accounts (
    account_id text PRIMARY KEY,
    bank_name text NOT NULL,
    customer_id text NOT NULL REFERENCES bank.customers,
    -- True when the sample holds every transaction of this account.
    has_full_history boolean NOT NULL
);
CREATE INDEX IF NOT EXISTS accounts_customer_idx ON bank.accounts (customer_id);

CREATE TABLE IF NOT EXISTS bank.transactions (
    txn_id text PRIMARY KEY,
    ts timestamp NOT NULL,
    from_account text NOT NULL REFERENCES bank.accounts,
    to_account text NOT NULL REFERENCES bank.accounts,
    amount_paid numeric(24, 6) NOT NULL,
    currency_paid text NOT NULL,
    amount_received numeric(24, 6) NOT NULL,
    currency_received text NOT NULL,
    amount_usd numeric(24, 2) NOT NULL,
    payment_format text NOT NULL
);
CREATE INDEX IF NOT EXISTS transactions_from_idx ON bank.transactions (from_account, ts);
CREATE INDEX IF NOT EXISTS transactions_to_idx ON bank.transactions (to_account, ts);

CREATE TABLE IF NOT EXISTS bank.alerts (
    alert_id text PRIMARY KEY,
    account_id text NOT NULL REFERENCES bank.accounts,
    alert_date date NOT NULL,
    rules text[] NOT NULL,
    reason text NOT NULL,
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed', 'escalated')),
    is_synthetic boolean NOT NULL DEFAULT true CHECK (is_synthetic)
);
CREATE INDEX IF NOT EXISTS alerts_status_idx ON bank.alerts (status, alert_id);

CREATE TABLE IF NOT EXISTS bank.rule_chunks (
    chunk_id text PRIMARY KEY,
    document text NOT NULL,
    page integer NOT NULL,
    content text NOT NULL,
    search tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    embedding vector(384)
);
CREATE INDEX IF NOT EXISTS rule_chunks_search_idx ON bank.rule_chunks USING gin (search);

CREATE TABLE IF NOT EXISTS app.users (
    username text PRIMARY KEY,
    password_hash text NOT NULL,
    role text NOT NULL CHECK (role IN ('investigator', 'viewer')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.investigations (
    investigation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    alert_id text NOT NULL REFERENCES bank.alerts,
    status text NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'awaiting_review', 'approved', 'rejected', 'failed')),
    recommendation text CHECK (recommendation IN ('CLOSE', 'ESCALATE')),
    report jsonb,
    evidence jsonb,
    usage jsonb,
    error text,
    started_by text NOT NULL REFERENCES app.users,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    decided_by text REFERENCES app.users,
    final_outcome text CHECK (final_outcome IN ('CLOSE', 'ESCALATE')),
    decision_note text,
    decided_at timestamptz,
    is_example boolean NOT NULL DEFAULT false,
    -- The database itself refuses a final decision that has no human behind it.
    CONSTRAINT decision_needs_human CHECK (
        (status IN ('approved', 'rejected'))
        = (decided_by IS NOT NULL AND decided_at IS NOT NULL AND final_outcome IS NOT NULL)
    ),
    CONSTRAINT example_needs_decision CHECK (NOT is_example OR status IN ('approved', 'rejected'))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_investigation_idx
    ON app.investigations (alert_id) WHERE status IN ('running', 'awaiting_review');

CREATE TABLE IF NOT EXISTS app.audit_log (
    event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    investigation_id uuid REFERENCES app.investigations,
    actor text NOT NULL,
    event text NOT NULL,
    details jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS audit_investigation_idx ON app.audit_log (investigation_id, event_id);
CREATE INDEX IF NOT EXISTS audit_actor_idx ON app.audit_log (actor, event, created_at);

CREATE OR REPLACE FUNCTION app.block_audit_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END $$;
CREATE OR REPLACE TRIGGER audit_no_change BEFORE UPDATE OR DELETE ON app.audit_log
    FOR EACH ROW EXECUTE FUNCTION app.block_audit_change();
CREATE OR REPLACE TRIGGER audit_no_truncate BEFORE TRUNCATE ON app.audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION app.block_audit_change();

CREATE TABLE IF NOT EXISTS evaluation.transaction_labels (
    txn_id text PRIMARY KEY REFERENCES bank.transactions,
    is_laundering boolean NOT NULL,
    pattern text
);
CREATE TABLE IF NOT EXISTS evaluation.alert_truth (
    alert_id text PRIMARY KEY REFERENCES bank.alerts,
    is_suspicious boolean NOT NULL,
    split text NOT NULL CHECK (split IN ('dev', 'test'))
);
CREATE TABLE IF NOT EXISTS evaluation.sample_facts (
    fact text PRIMARY KEY,
    value bigint NOT NULL
);
