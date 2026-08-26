from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id               TEXT PRIMARY KEY,
    salt             BLOB NOT NULL,
    nonce            BLOB NOT NULL,
    tag              BLOB NOT NULL,
    filename_nonce   BLOB NOT NULL,
    filename_tag     BLOB NOT NULL,
    filename_ct      BLOB NOT NULL,
    size_bytes       INTEGER NOT NULL,
    created_at       TEXT NOT NULL,
    expires_at       TEXT NOT NULL,
    burn_after_read  INTEGER NOT NULL DEFAULT 0,
    failed_attempts  INTEGER NOT NULL DEFAULT 0
);
"""


def init_db() -> None:
    Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        conn.execute(SCHEMA)


@contextmanager
def get_conn():
    conn = sqlite3.connect(settings.db_path, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def insert_file(
    file_id: str,
    salt: bytes,
    nonce: bytes,
    tag: bytes,
    filename_nonce: bytes,
    filename_tag: bytes,
    filename_ct: bytes,
    size_bytes: int,
    expiry_hours: int,
    burn_after_read: bool,
) -> str:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=expiry_hours)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO files
               (id, salt, nonce, tag, filename_nonce, filename_tag, filename_ct,
                size_bytes, created_at, expires_at, burn_after_read, failed_attempts)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
            (
                file_id, salt, nonce, tag, filename_nonce, filename_tag, filename_ct,
                size_bytes, now.isoformat(), expires_at.isoformat(), int(burn_after_read),
            ),
        )
    return expires_at.isoformat()


def get_file(file_id: str) -> sqlite3.Row | None:
    with get_conn() as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,))
        return cur.fetchone()


def delete_file(file_id: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM files WHERE id = ?", (file_id,))
    path = Path(settings.upload_dir) / file_id
    path.unlink(missing_ok=True)


def increment_failed_attempts(file_id: str) -> int:
    with get_conn() as conn:
        conn.execute(
            "UPDATE files SET failed_attempts = failed_attempts + 1 WHERE id = ?",
            (file_id,),
        )
        conn.row_factory = sqlite3.Row
        cur = conn.execute("SELECT failed_attempts FROM files WHERE id = ?", (file_id,))
        row = cur.fetchone()
        return row["failed_attempts"] if row else 0


def is_expired(row: sqlite3.Row) -> bool:
    expires_at = datetime.fromisoformat(row["expires_at"])
    return datetime.now(timezone.utc) >= expires_at


def purge_expired() -> int:
    """Delete expired records and their ciphertext blobs. Returns count removed."""
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute("SELECT id FROM files WHERE expires_at <= ?", (now,))
        expired_ids = [r["id"] for r in cur.fetchall()]
        conn.execute("DELETE FROM files WHERE expires_at <= ?", (now,))
    for fid in expired_ids:
        (Path(settings.upload_dir) / fid).unlink(missing_ok=True)
    return len(expired_ids)
