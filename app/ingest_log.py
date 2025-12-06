"""
SQLite-based change-log for discovered PDFs.

Schema (table: pdf_ingest_log):
- pdf_url (TEXT PRIMARY KEY)
- checksum (TEXT)
- ingest_status (TEXT)  # e.g., pending, downloaded, parsed, failed
- created_at (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)
- updated_at (TIMESTAMP DEFAULT CURRENT_TIMESTAMP)

Deduplication is enforced by the PRIMARY KEY on pdf_url.
"""

import sqlite3
from contextlib import contextmanager
from typing import Iterable, List, Optional, Tuple

DEFAULT_DB_PATH = "ingest_log.db"
TABLE_NAME = "pdf_ingest_log"


@contextmanager
def connect(db_path: str = DEFAULT_DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: str = DEFAULT_DB_PATH):
    with connect(db_path) as conn:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {TABLE_NAME} (
                pdf_url TEXT PRIMARY KEY,
                checksum TEXT,
                ingest_status TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trig_{TABLE_NAME}_updated_at
            AFTER UPDATE ON {TABLE_NAME}
            FOR EACH ROW
            BEGIN
                UPDATE {TABLE_NAME}
                SET updated_at = CURRENT_TIMESTAMP
                WHERE pdf_url = old.pdf_url;
            END;
            """
        )


def upsert_pdf(pdf_url: str, checksum: Optional[str], ingest_status: str, db_path: str = DEFAULT_DB_PATH):
    """
    Insert or update a record for a PDF by URL.
    Deduplication is enforced by the primary key (pdf_url).
    """
    with connect(db_path) as conn:
        conn.execute(
            f"""
            INSERT INTO {TABLE_NAME} (pdf_url, checksum, ingest_status)
            VALUES (?, ?, ?)
            ON CONFLICT(pdf_url) DO UPDATE SET
                checksum = excluded.checksum,
                ingest_status = excluded.ingest_status;
            """,
            (pdf_url, checksum, ingest_status),
        )


def list_unseen(pdf_urls: Iterable[str], db_path: str = DEFAULT_DB_PATH) -> List[str]:
    """
    Return URLs that are not present in the log (useful before downloading).
    """
    urls = list(pdf_urls)
    if not urls:
        return []
    placeholders = ",".join("?" for _ in urls)
    with connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT pdf_url FROM {TABLE_NAME} WHERE pdf_url IN ({placeholders});",
            urls,
        ).fetchall()
    seen = {r[0] for r in rows}
    return [u for u in urls if u not in seen]


def get_status(pdf_url: str, db_path: str = DEFAULT_DB_PATH) -> Optional[Tuple[str, Optional[str]]]:
    """
    Return (status, checksum) if present.
    """
    with connect(db_path) as conn:
        row = conn.execute(
            f"SELECT ingest_status, checksum FROM {TABLE_NAME} WHERE pdf_url = ?;",
            (pdf_url,),
        ).fetchone()
    if not row:
        return None
    return row[0], row[1]


def list_by_status(status: str, db_path: str = DEFAULT_DB_PATH) -> List[str]:
    with connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT pdf_url FROM {TABLE_NAME} WHERE ingest_status = ? ORDER BY created_at DESC;",
            (status,),
        ).fetchall()
    return [r[0] for r in rows]


if __name__ == "__main__":
    init_db()
    print(f"Initialized {DEFAULT_DB_PATH} with table {TABLE_NAME}")
