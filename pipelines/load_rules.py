"""Split official RBI PDFs into passages and store them for search.

Run:  uv run python pipelines/load_rules.py

Put the PDFs you downloaded from rbi.org.in in data/rbi/ first. Use short file names, such as
kyc-2025.pdf, because the name becomes part of each citation: RULE-KYC-2025-P12-1.
"""

import os
import re
from pathlib import Path

import psycopg
from aml_agent.rules_search import embed
from dotenv import load_dotenv
from pypdf import PdfReader

FOLDER = Path("data/rbi")
CHUNK_CHARS = 900
MIN_CHARS = 80


def split_page(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Join whole sentences until a passage is full. Each passage repeats one sentence of the
    previous one, so a rule that crosses the border is still readable."""
    sentences = re.split(r"(?<=[.;:])\s+", re.sub(r"\s+", " ", text).strip())
    chunks, current = [], []
    for sentence in sentences:
        if current and len(" ".join([*current, sentence])) > size:
            chunks.append(" ".join(current))
            overlap = current[-1:] if len(current[-1]) < size // 3 else []
            current = overlap
        current.append(sentence)
    if current:
        chunks.append(" ".join(current))
    return [chunk for chunk in chunks if len(chunk) >= MIN_CHARS]


def read_pdf(path: Path) -> list[tuple[str, str, int, str]]:
    slug = re.sub(r"[^A-Z0-9]+", "-", path.stem.upper()).strip("-")
    rows = []
    for page_number, page in enumerate(PdfReader(path).pages, start=1):
        for index, chunk in enumerate(split_page(page.extract_text() or ""), start=1):
            rows.append((f"RULE-{slug}-P{page_number}-{index}", path.stem, page_number, chunk))
    return rows


def store(admin_url: str, rows: list[tuple[str, str, int, str]]) -> bool:
    vectors = embed([row[3] for row in rows])
    with psycopg.connect(admin_url) as conn:
        conn.execute("TRUNCATE bank.rule_chunks")
        with conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO bank.rule_chunks (chunk_id, document, page, content, embedding)"
                " VALUES (%s, %s, %s, %s, %s::vector)",
                [(*row, str(vectors[i]) if vectors else None) for i, row in enumerate(rows)],
            )
    return bool(vectors)


def main() -> None:
    load_dotenv(".env")
    rows = [row for path in sorted(FOLDER.glob("*.pdf")) for row in read_pdf(path)]
    if not rows:
        raise SystemExit("No readable PDF in data/rbi. Download it from rbi.org.in first.")
    with_vectors = store(os.environ["DATABASE_ADMIN_URL"], rows)
    print(f"Stored {len(rows)} passages. Meaning search: {'on' if with_vectors else 'off'}.")


if __name__ == "__main__":
    main()
