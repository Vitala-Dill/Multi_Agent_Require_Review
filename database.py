"""SQLite 初始化与数据访问。

sqlite3 是 Python 标准库，无需额外安装依赖。
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = os.getenv("DB_PATH", "review.db")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id           TEXT PRIMARY KEY,
                title        TEXT NOT NULL,
                file_name    TEXT NOT NULL,
                status       TEXT NOT NULL DEFAULT 'pending',
                final_report TEXT,
                created_at   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS documents (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                file_name  TEXT NOT NULL,
                content    TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            );

            CREATE TABLE IF NOT EXISTS messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                round      INTEGER NOT NULL,
                agent      TEXT NOT NULL,
                agent_name TEXT NOT NULL,
                content    TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES sessions(id)
            );

            CREATE INDEX IF NOT EXISTS idx_messages_session
                ON messages(session_id);
            """
        )


def create_session(session_id: str, title: str, file_name: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, file_name, status, created_at) "
            "VALUES (?, ?, ?, 'pending', ?)",
            (session_id, title, file_name, now()),
        )


def get_session(session_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    return dict(row) if row else None


def list_sessions() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, title, file_name, status, created_at "
            "FROM sessions ORDER BY created_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def update_session_status(
    session_id: str, status: str, final_report: str | None = None
) -> None:
    with get_conn() as conn:
        if final_report is None:
            conn.execute(
                "UPDATE sessions SET status = ? WHERE id = ?", (status, session_id)
            )
        else:
            conn.execute(
                "UPDATE sessions SET status = ?, final_report = ? WHERE id = ?",
                (status, final_report, session_id),
            )


def save_document(session_id: str, file_name: str, content: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO documents (session_id, file_name, content, created_at) "
            "VALUES (?, ?, ?, ?)",
            (session_id, file_name, content, now()),
        )


def get_document(session_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE session_id = ? "
            "ORDER BY id DESC LIMIT 1",
            (session_id,),
        ).fetchone()
    return dict(row) if row else None


def save_message(
    session_id: str, round_no: int, agent: str, agent_name: str, content: str
) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO messages "
            "(session_id, round, agent, agent_name, content, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, round_no, agent, agent_name, content, now()),
        )


def get_messages(session_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT round, agent, agent_name, content, created_at "
            "FROM messages WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
    return [dict(row) for row in rows]
