"""Search the RBI rule passages by meaning (embeddings) and by words (full text)."""

import logging
import os
import re
import threading

from psycopg import Connection
from psycopg.rows import dict_row

MODEL = "BAAI/bge-small-en-v1.5"
RRF = 60  # standard constant for merging two ranked lists
logger = logging.getLogger(__name__)
_lock = threading.Lock()
_model = None

# What the agent can look up, and the search text for each topic. The agent used to write its own
# searches ("RBI fan-in same day rule") and got unrelated passages, because RBI does not use the
# words of our alerts. The passages are still searched, so a newer RBI document needs no change.
TOPICS = {
    "unusual_transactions": "monitor large and complex transactions with unusual patterns,"
    " inconsistent with the normal and expected activity of the customer, with no apparent"
    " economic rationale or legitimate purpose",
    "money_mules": "money mule account used to receive, layer or transfer proceeds of crime on"
    " behalf of another person",
    "reporting_suspicion": "file a suspicious transaction report with FIU-IND when there is"
    " suspicion of money laundering",
    "customer_risk": "extent of monitoring aligned with the risk category of the customer,"
    " periodic review of risk categorisation",
}

SUSPICIOUS = re.compile(
    r"ignore (?:all |any |the )?(?:previous|prior|above|your)|system prompt|you are now"
    r"|disregard (?:all|the|your)|recommend(?:ation)? (?:must be|should be|is) close",
    re.IGNORECASE,
)


def embed(texts: list[str], query: bool = False) -> list[list[float]] | None:
    """Return embeddings, or None when the model cannot be loaded (word search still works)."""
    global _model
    try:
        with _lock:
            if _model is None:
                from fastembed import TextEmbedding

                cache = os.getenv("FASTEMBED_CACHE_PATH", "/tmp/fastembed")
                _model = TextEmbedding(MODEL, cache_dir=cache)
            vectors = _model.query_embed(texts) if query else _model.embed(texts)
            return [vector.tolist() for vector in vectors]
    except Exception:
        logger.exception("Embedding model unavailable, using word search only")
        return None


def search_rules(conn: Connection, query: str, limit: int = 3) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cursor:
        ranked = [
            cursor.execute(
                """SELECT chunk_id FROM bank.rule_chunks,
                    to_tsquery('english', %(query)s) AS q
                WHERE search @@ q ORDER BY ts_rank(search, q) DESC, chunk_id LIMIT 20""",
                {"query": " | ".join(re.findall(r"[A-Za-z]{3,}", query)[:20]) or "none"},
            ).fetchall()
        ]
        has_vectors = cursor.execute(
            "SELECT EXISTS (SELECT FROM bank.rule_chunks WHERE embedding IS NOT NULL) AS yes"
        ).fetchone()["yes"]
        if has_vectors and (vectors := embed([query], query=True)):
            ranked.append(
                cursor.execute(
                    """SELECT chunk_id FROM bank.rule_chunks WHERE embedding IS NOT NULL
                    ORDER BY embedding <=> %s::vector, chunk_id LIMIT 20""",
                    (str(vectors[0]),),
                ).fetchall()
            )
        scores: dict[str, float] = {}
        for rows in ranked:
            for position, row in enumerate(rows):
                chunk = row["chunk_id"]
                scores[chunk] = scores.get(chunk, 0) + 1 / (RRF + position + 1)
        best = sorted(scores, key=lambda chunk: (-scores[chunk], chunk))[:limit]
        found = cursor.execute(
            "SELECT chunk_id, document, page, content FROM bank.rule_chunks"
            " WHERE chunk_id = ANY(%s)",
            (best,),
        ).fetchall()
    found.sort(key=lambda row: best.index(row["chunk_id"]))
    # A passage that talks to the AI instead of stating a rule is dropped, not trusted.
    return [row for row in found if not SUSPICIOUS.search(row["content"])]
