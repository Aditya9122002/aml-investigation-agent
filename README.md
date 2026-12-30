# AML Investigation Agent

An AI agent that investigates money-laundering alerts, then stops and lets a person decide.

**Live site: [aml-investigation-agent-delta.vercel.app](https://aml-investigation-agent-delta.vercel.app)**. You can read finished investigations without a login. Starting a new one needs an investigator account.

https://github.com/user-attachments/assets/434c44fa-9c86-4efc-a9da-13c50d4b83d8

*A 60-second tour of one agent run, on ALERT-0006. The Escalate click at the end is a demonstration: no person has decided that alert yet.*

Give it one alert. It reads the customer's transactions, follows the money between accounts, looks up RBI rules, and writes a report that recommends **Close** or **Escalate**. Every claim in the report links to its proof. An investigator approves or rejects it, and every step is logged.

> All data is synthetic. This is a portfolio project, not a bank system.

## How it works

```mermaid
flowchart LR
    U[Investigator] --> W[React dashboard]
    W --> A[FastAPI]
    A --> G

    subgraph G [LangGraph workflow]
        direction TB
        O[Open case] --> I[Investigate]
        I <--> T[Read-only tools]
        I --> R[Write report]
        R --> C{Citations valid?}
        C -- "no, one rewrite" --> R
        C -- yes --> H[Wait for a person]
    end

    T --> P[(PostgreSQL and pgvector)]
    T --> N[(Neo4j)]
    I --> L[Groq LLM]
    R --> L
    A --> D[(Audit log)]
```

1. **Open case.** Loads the alert and the customer profile.
2. **Investigate.** The LLM picks from four typed tools, for at most 6 rounds: account overview, transactions, money flow and RBI rule search.
3. **Write report.** The LLM returns structured output: findings, citations, what is missing, and a recommendation.
4. **Check citations.** Code, not the LLM, checks that each cited ID exists and that each number appears in the cited evidence. A bad draft gets one rewrite. Claims that still fail are removed. If nothing is left, the report becomes a low-confidence Escalate.
5. **Wait for a person.** LangGraph saves its state in PostgreSQL and pauses.

## Safety

| Risk | What stops it |
| --- | --- |
| The LLM changes data | The agent's database login can only read. PostgreSQL blocks everything else. |
| The LLM writes its own SQL or Cypher | It can only choose a tool and fill in checked fields. Queries are fixed and use parameters. |
| The agent closes a case itself | Only the decision endpoint can. A database constraint also refuses a final status without a person's name. |
| Invented evidence | Citation and number checks in code, described above. |
| Prompt injection in data | Rule passages that address the AI are dropped. Even if an injection works, the agent has no tool that can do harm, and fake citations fail the checks. |
| Leaking customer data | Account numbers and names become codes such as `ACC-001` before the LLM or the logs see them. |
| Cheating with the answers | Laundering labels are in a separate schema that the app and agent logins cannot read. |
| Edited history | The audit log is append-only. Triggers refuse updates and deletes, even from the admin login. |

Each row has an automated test in [tests/](tests/).

## Results

Simple rules, measured on 369 test alerts with `uv run python -m evals.baseline`:

| Method | Correct | Suspicious cases caught | Innocent cases escalated |
| --- | --- | --- | --- |
| Simple rules | 55.6% (95% range 50.5 to 60.5) | 78.7% | 70.9% |
| Escalate everything | 53.4% (95% range 48.3 to 58.4) | 100% | 100% |

**The agent has not been measured yet.** Its numbers go here after `uv run python -m evals.run_agent` has run on the same alerts.

Limits to know about:

- 1,666 of the 2,034 laundering accounts in the sample never raise an alert. The agent only sees alerts, so it cannot catch them.
- About half of the alerts are suspicious, because the sample keeps complete laundering patterns. In a real bank the share is far lower, so precision here does not carry over.
- Customer profiles are generated, so they are weak evidence.

More about the data in [docs/DATA.md](docs/DATA.md).

## Stack

Python 3.12, FastAPI, LangGraph, PostgreSQL with pgvector (Supabase), Neo4j Aura, Groq (`openai/gpt-oss-120b`), FastEmbed, Langfuse, React, TypeScript, Vite, Pytest, GitHub Actions, Vercel.

If Neo4j does not answer, the same money-flow questions run in PostgreSQL. A CI test checks that both give the same answers.

## Run it

You need [uv](https://docs.astral.sh/uv/), Node.js, and the accounts in [docs/DEPLOY.md](docs/DEPLOY.md). Put the three `HI-Small` files from the [Kaggle dataset](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml) in `data/raw/` and copy `.env.example` to `.env`.

```powershell
uv sync
uv run python pipelines/build_sample.py
uv run python pipelines/setup_database.py
uv run python pipelines/load_graph.py
uv run python pipelines/load_rules.py
uv run python pipelines/create_user.py
```

Then start the two servers in separate terminals and open http://localhost:5173.

```powershell
uv run uvicorn main:app --app-dir backend --port 8000
```

```powershell
npm --prefix frontend install; npm --prefix frontend run dev
```

Run the tests with `uv run pytest`. They start their own small PostgreSQL and need no accounts.

## Folders

| Folder | What is in it |
| --- | --- |
| `backend/aml_agent/` | Agent, tools, guardrails and API |
| `backend/migrations/` | Tables, constraints and database logins |
| `frontend/` | React dashboard |
| `pipelines/` | Scripts that prepare and load the data |
| `evals/` | Baseline and agent evaluation |
| `tests/` | Unit, database, API and security tests |
| `docs/` | Decisions, data, deployment, demo and learning notes |
