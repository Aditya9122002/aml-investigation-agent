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
