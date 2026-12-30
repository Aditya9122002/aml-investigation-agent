# Learning notes

## Lesson 1: AML and graphs (Phase 0)

### AML words

- **Money laundering:** making illegal money look legal. The stages are placement (enter the system), layering (move it around to hide the source) and integration (use it as clean money).
- **Alert:** a rule saying "this looks unusual". It is not proof.
- **False alarm (false positive):** an alert on normal activity.
- **CLOSE / ESCALATE:** no further action, or send for deeper review.

### Money-flow patterns

- **Fan-in:** many accounts send to one account.
- **Fan-out:** one account sends to many accounts.
- **Cycle:** money returns to the account where it started.

These shapes can also be innocent. A salary run is a fan-out.

### Graph words

- **Node:** a thing, such as an account.
- **Relationship:** a directed connection between nodes, such as a transfer.
- **Property:** a detail on either one, such as an amount.
- **Cypher:** Neo4j's query language. Its patterns look like the graph: `(a)-[:SENT]->(b)`.

### Why use a graph database?

Following money through several accounts needs one join per hop in SQL, or a recursive query. In Cypher, a multi-hop path is one pattern.

## Read-only tools and the agent loop (Phase 2)

- **Agent loop:** the LLM asks for a tool, our code runs it, the result goes back, and this repeats until the LLM says DONE or reaches 6 rounds.
- **Tool calling:** the LLM never runs anything. It returns a name and arguments, and our code decides whether to accept them.
- **Least privilege:** the agent has its own database login that can only read. If our code had a bug, the database would still refuse.
- See `backend/aml_agent/tools.py`.

## The graph in practice (Phase 3)

A cycle must also make sense in time: each transfer happens after the one before it. Without that check, unrelated payments look like a loop. See `backend/aml_agent/money_flow.py`, which has every question in both SQL and Cypher.

## RAG (Phase 4)

- **Chunk:** a short passage of the RBI document with its own ID and page number, so it can be cited.
- **Embedding:** a list of numbers that stands for meaning. "Who do we tell about laundering?" lands near "report suspicious transactions" even with no shared words.
- **Hybrid search:** search by meaning and by exact words, then merge the two lists. Exact words help with terms such as "PEP" or "KYC".
- See `backend/aml_agent/rules_search.py`.

**What went wrong in the first real run:** the report cited a real RBI passage that had nothing to do with the claim. The ID existed, so the check passed. The cause was the search: the agent used our words ("fan-in"), and RBI uses other words ("transactions with unusual patterns"). Meaning search always returns the closest passage, even when nothing is close. We fixed the search (four tested topics) and the check (a rule citation must say what RBI asks for).

## LangGraph (Phase 5)

- **State:** one dictionary that every step reads and updates.
- **Checkpoint:** the saved state. Ours is in PostgreSQL, so the server can restart while a case waits for a person.
- **Interrupt:** pauses the graph until someone answers. The step runs again from its first line when it continues, so nothing before the interrupt may have a side effect.
- See `backend/aml_agent/agent.py`.

## Evals (Phase 6)

- **Recall:** of the suspicious cases, how many did we escalate?
- **Precision:** of the cases we escalated, how many were suspicious?
- **Baseline:** the simplest method that could work. A result means little without one.
- **Dev and test split:** tune on dev, report on test. Tuning on test is like seeing the exam first.
- **95% range:** with few test cases the true rate could be quite different. The range says how different.

**A test score cannot find every mistake.** All citation checks passed on a report about the wrong day, because every number in it was real. A person found it by comparing the report with the alert. So read some reports yourself before you trust a score. When you find a mistake, add a test for it, then fix the cause. Here the cause was our tool, not the AI (`docs/DECISIONS.md`, 014).

## Guardrails and observability (Phase 7)

- **Prompt injection:** text in the data that tries to give the LLM orders. We assume it can work, and make sure it gains nothing.
- **Masking:** real account numbers become `ACC-001` before the LLM sees them, and change back only for the investigator.
- **Audit log or trace?** The audit log is the legal record of who did what, and nobody can edit it. A trace is for developers: prompts, times and tokens.

## Interview questions

Answer out loud first, then check the file.

1. Does one real transaction ID prove the claim "received money from 40 accounts"? (`report.py`)
2. Which costs a bank more, a false alarm or a missed case? What does that mean for recall and precision? (`evals/scoring.py`)
3. The LLM is tricked into calling a tool named `close_alert`. What happens, step by step? (`tests/test_api.py`)
4. Why does the approval rule exist in the API, in the database and not only in the prompt? (`service.py`, `001_schema.sql`)
5. Why must nothing with a side effect come before `interrupt()`? (`agent.py`)
6. Why use both word search and meaning search? (`rules_search.py`)
7. Neo4j is paused. What does the user notice? (`money_flow.py`)
8. The sample has 54% suspicious alerts. Which numbers would change in a real bank, and why? (`docs/DATA.md`)
9. Two investigators press Start on the same alert at the same moment. What stops a double run? (`service.py`)
10. What false claim could still pass the citation check? How would you catch it? (`docs/DECISIONS.md`, 010)
11. A report describes the wrong day, and every citation check passes. How is that possible, and how did we fix it? (`tools.py`, `report.py`)
