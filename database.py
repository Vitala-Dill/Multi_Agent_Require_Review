"""SQLite 初始化与数据访问。

采用三表结构：review_session（会话）、agent_message（发言）、review_vote（投票）。
标准库 sqlite3，无 ORM；所有访问通过 get_conn() 上下文管理器完成。
"""

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DEFAULT_DB_PATH = "review.db"

# 模拟投票的固定角色顺序，与 agent/prompts.py 中的四位评审保持一致。
REVIEW_ROLES = ("product", "architect", "tester", "ux")


def _db_path() -> str:
    """每次调用读取环境变量，测试可在用例内切换临时库。"""
    return os.getenv("DB_PATH", DEFAULT_DB_PATH)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_conn():
    conn = sqlite3.connect(_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _ensure_review_session_columns(conn: sqlite3.Connection) -> None:
    """为旧库补齐 review_session 的新增列。

    只对缺失列执行 ALTER TABLE ADD COLUMN，不重建表、不删除数据；
    通过 PRAGMA table_info 检测，因此可重复调用。
    """
    existing = {
        row[1] for row in conn.execute("PRAGMA table_info(review_session)")
    }
    additions = (
        ("verdict", "TEXT"),
        ("final_report", "TEXT"),
        ("rounds", "INTEGER NOT NULL DEFAULT 2"),
    )
    for column, ddl in additions:
        if column not in existing:
            conn.execute(f"ALTER TABLE review_session ADD COLUMN {column} {ddl}")


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS review_session (
                id                  TEXT PRIMARY KEY,
                title               TEXT NOT NULL,
                file_name           TEXT NOT NULL,
                requirement_content TEXT NOT NULL,
                status              TEXT NOT NULL DEFAULT 'pending',
                verdict             TEXT,
                final_report        TEXT,
                rounds              INTEGER NOT NULL DEFAULT 2,
                create_time         TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_review_session_create_time
                ON review_session(create_time DESC);

            CREATE INDEX IF NOT EXISTS idx_review_session_status
                ON review_session(status);

            CREATE TABLE IF NOT EXISTS agent_message (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id  TEXT NOT NULL,
                agent       TEXT NOT NULL,
                agent_name  TEXT NOT NULL,
                round       INTEGER NOT NULL DEFAULT 1,
                content     TEXT NOT NULL,
                create_time TEXT NOT NULL,
                CONSTRAINT fk_agent_message_session
                    FOREIGN KEY (session_id) REFERENCES review_session(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_agent_message_session
                ON agent_message(session_id, round, id);

            CREATE UNIQUE INDEX IF NOT EXISTS uq_agent_message_round
                ON agent_message(session_id, round, agent);

            CREATE TABLE IF NOT EXISTS review_vote (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id   TEXT NOT NULL,
                agent        TEXT NOT NULL,
                agent_name   TEXT NOT NULL,
                vote         TEXT NOT NULL,
                vote_comment TEXT NOT NULL,
                create_time  TEXT NOT NULL,
                CONSTRAINT fk_review_vote_session
                    FOREIGN KEY (session_id) REFERENCES review_session(id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_review_vote_session
                ON review_vote(session_id);

            CREATE UNIQUE INDEX IF NOT EXISTS uq_review_vote_agent
                ON review_vote(session_id, agent);
            """
        )
        _ensure_review_session_columns(conn)


def create_session(
    session_id: str, title: str, file_name: str, content: str, rounds: int = 2
) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO review_session "
            "(id, title, file_name, requirement_content, status, rounds, create_time) "
            "VALUES (?, ?, ?, ?, 'pending', ?, ?)",
            (session_id, title, file_name, content, rounds, now()),
        )


def get_session(session_id: str) -> dict | None:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, title, file_name, status, verdict, final_report, rounds, "
            "create_time AS created_at FROM review_session WHERE id = ?",
            (session_id,),
        ).fetchone()
    return dict(row) if row else None


def list_sessions() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, title, file_name, status, verdict, rounds, "
            "create_time AS created_at FROM review_session "
            "ORDER BY create_time DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def claim_session(session_id: str, rounds: int) -> bool:
    """原子抢占待评审会话，并清空上一次失败留下的半成品。

    单条条件更新保证并发启动时只有一个请求能把状态改为 running。
    """
    with get_conn() as conn:
        cursor = conn.execute(
            "UPDATE review_session "
            "SET status = 'running', rounds = ?, final_report = NULL, verdict = NULL "
            "WHERE id = ? AND status IN ('pending', 'failed')",
            (rounds, session_id),
        )
        if cursor.rowcount == 0:
            return False
        conn.execute("DELETE FROM review_vote WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM agent_message WHERE session_id = ?", (session_id,))
    return True


def mark_session_failed(session_id: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE review_session "
            "SET status = 'failed', final_report = NULL, verdict = NULL "
            "WHERE id = ?",
            (session_id,),
        )


def get_document(session_id: str) -> dict | None:
    """兼容原有调用：从会话表读取需求正文。"""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT requirement_content, file_name, create_time "
            "FROM review_session WHERE id = ?",
            (session_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "content": row["requirement_content"],
        "file_name": row["file_name"],
        "created_at": row["create_time"],
    }


def save_message(
    session_id: str, round_no: int, agent: str, agent_name: str, content: str
) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO agent_message "
            "(session_id, agent, agent_name, round, content, create_time) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, agent, agent_name, round_no, content, now()),
        )


def get_messages(session_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT round, agent, agent_name, content, create_time AS created_at "
            "FROM agent_message WHERE session_id = ? ORDER BY id",
            (session_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def save_votes(session_id: str, votes: list[dict]) -> None:
    """写入主席模拟的 4 张专家票。调用前应保证该会话没有旧投票。"""
    with get_conn() as conn:
        conn.executemany(
            "INSERT INTO review_vote "
            "(session_id, agent, agent_name, vote, vote_comment, create_time) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    session_id,
                    item["agent"],
                    item["agent_name"],
                    item["vote"],
                    item["reason"],
                    now(),
                )
                for item in votes
            ],
        )


def get_votes(session_id: str) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT agent, agent_name, vote, vote_comment AS reason, "
            "create_time AS created_at FROM review_vote "
            "WHERE session_id = ? "
            "ORDER BY CASE agent "
            "    WHEN 'product' THEN 0 "
            "    WHEN 'architect' THEN 1 "
            "    WHEN 'tester' THEN 2 "
            "    WHEN 'ux' THEN 3 "
            "    ELSE 4 "
            "END, id",
            (session_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def finish_session(session_id: str, final_report: str, verdict: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE review_session "
            "SET status = 'done', final_report = ?, verdict = ? WHERE id = ?",
            (final_report, verdict, session_id),
        )


def save_review_result(session_id: str, result: dict) -> None:
    """在单个事务内替换某次评审的消息、票数并将会话置为 done。

    任一环节失败时连接关闭且不提交，消息、票数与会话状态整体回滚。
    """
    votes = result.get("votes") or []
    _validate_votes(votes)
    messages = result.get("messages") or []
    report = result.get("report", "")
    verdict = result.get("verdict", "")

    with get_conn() as conn:
        conn.execute("DELETE FROM review_vote WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM agent_message WHERE session_id = ?", (session_id,))
        conn.executemany(
            "INSERT INTO agent_message "
            "(session_id, agent, agent_name, round, content, create_time) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    session_id,
                    item["agent"],
                    item["agent_name"],
                    item["round"],
                    item["content"],
                    now(),
                )
                for item in messages
            ],
        )
        conn.executemany(
            "INSERT INTO review_vote "
            "(session_id, agent, agent_name, vote, vote_comment, create_time) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    session_id,
                    item["agent"],
                    item["agent_name"],
                    item["vote"],
                    item["reason"],
                    now(),
                )
                for item in votes
            ],
        )
        cursor = conn.execute(
            "UPDATE review_session "
            "SET status = 'done', verdict = ?, final_report = ? WHERE id = ?",
            (verdict, report, session_id),
        )
        if cursor.rowcount == 0:
            raise ValueError("会话不存在")


def _validate_votes(votes: list[dict]) -> None:
    """校验票数恰好 4 张、角色唯一且覆盖固定角色集合。"""
    if len(votes) != len(REVIEW_ROLES):
        raise ValueError("每次评审必须恰好包含 4 张投票")
    agents = [item.get("agent") for item in votes]
    if len(set(agents)) != len(agents):
        raise ValueError("投票角色重复")
    missing = set(REVIEW_ROLES) - set(agents)
    if missing:
        raise ValueError(f"投票缺少角色：{'、'.join(sorted(missing))}")
    unknown = set(agents) - set(REVIEW_ROLES)
    if unknown:
        raise ValueError(f"投票包含未知角色：{'、'.join(sorted(unknown))}")


def clear_session_results(session_id: str) -> None:
    """删除某次评审产生的消息与投票，用于失败重试前清理半成品。"""
    with get_conn() as conn:
        conn.execute("DELETE FROM review_vote WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM agent_message WHERE session_id = ?", (session_id,))
