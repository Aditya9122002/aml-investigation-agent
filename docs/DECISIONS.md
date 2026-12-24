# Decisions

## 001: No Docker on the development machine

- **Date:** 2026-12-24
- **Status:** Accepted (user's decision)
- **Why:** Not enough disk space.
- **Decision:** Develop against hosted databases. Any Dockerfile is built in the cloud, by Cloud Build or GitHub Actions.
- **Alternative:** Install PostgreSQL and Neo4j directly on Windows. This works offline but uses disk space and differs from the deployed setup.
- **Trade-off:** Development needs internet access, and queries are slower than with a local database.

## 002: Supabase for PostgreSQL and pgvector

- **Date:** 2026-12-24
- **Status:** Accepted (user's decision)
- **Why:** Hosted PostgreSQL with pgvector and custom login roles, so the database itself can block the agent from reading evaluation labels.
- **Alternative:** Neon. It does not pause free projects for inactivity and allows 1 GB per project, against Supabase's 500 MB.
- **Trade-off:** The sample must fit in 500 MB, and a free project pauses after 1 week of inactivity. We keep a rebuild script.

## 003: Groq as the LLM provider

- **Date:** 2026-12-24
- **Status:** Accepted (user's decision)
- **Decision:** Start with `openai/gpt-oss-120b`.
- **Alternative:** Mistral. Its free plan has no API usage, so it would need paid credits.
- **Trade-off:** Groq's free daily token limit restricts how many evals we can run each day.

## 004: Neo4j Aura Free for the graph

- **Date:** 2026-12-24
- **Status:** Accepted (approved by the user)
- **Why:** Multi-step money flows are easier to express in Cypher, and Aura needs no local install.
- **Alternative:** Recursive queries in PostgreSQL. This means one less service to run, but the queries are harder to write and read.
- **Trade-off:** Limited to 200k nodes and 400k relationships. It pauses after 3 days without a write and is deleted after 30 days paused. PostgreSQL stays the source of truth, so we can rebuild the graph.

## 005: Langfuse Cloud Free for tracing

- **Date:** 2026-12-24
- **Status:** Accepted (approved by the user)
- **Why:** Self-hosting needs several services (web, worker, PostgreSQL, Redis, ClickHouse, blob storage), which does not fit a machine without Docker.
- **Alternative:** Self-hosted Langfuse, which keeps traces on our own servers. A real bank may require this.
- **Trade-off:** Traces go to an outside service, so PII is masked before sending. The free plan includes 50k units a month and 30 days of data access.

## 006: Saved examples for visitors, login for live runs

- **Date:** 2026-12-24
- **Status:** Accepted (approved by the user)
- **Why:** Protects the Groq quota and limits abuse, while visitors can still see complete investigations.
- **Alternative:** Public live runs with strict rate limits.
- **Trade-off:** Visitors cannot try the agent themselves. Saved examples must come from real runs and be labelled as saved.
