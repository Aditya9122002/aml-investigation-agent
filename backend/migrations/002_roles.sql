-- Passwords are set by pipelines/setup_database.py, never written here.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'aml_agent') THEN
        CREATE ROLE aml_agent LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'aml_app') THEN
        CREATE ROLE aml_app LOGIN;
    END IF;
END $$;

REVOKE ALL ON SCHEMA bank, app, evaluation FROM PUBLIC;

-- The agent's login: read bank data and nothing else.
GRANT USAGE ON SCHEMA bank TO aml_agent;
GRANT SELECT ON ALL TABLES IN SCHEMA bank TO aml_agent;
ALTER ROLE aml_agent SET default_transaction_read_only = on;
ALTER ROLE aml_agent SET statement_timeout = '15s';
-- Supabase may keep pgvector in a schema called "extensions" instead of "public".
ALTER ROLE aml_agent SET search_path = bank, public, extensions;
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_namespace WHERE nspname = 'extensions') THEN
        GRANT USAGE ON SCHEMA extensions TO aml_agent;
    END IF;
END $$;

-- The backend's login: save investigations and append to the audit log.
GRANT USAGE ON SCHEMA bank, app TO aml_app;
GRANT SELECT ON ALL TABLES IN SCHEMA bank TO aml_app;
GRANT UPDATE (status) ON bank.alerts TO aml_app;
GRANT SELECT ON app.users TO aml_app;
GRANT SELECT, INSERT, UPDATE ON app.investigations TO aml_app;
GRANT SELECT, INSERT ON app.audit_log TO aml_app;
ALTER ROLE aml_app SET search_path = app, bank;
ALTER ROLE aml_app SET statement_timeout = '30s';
