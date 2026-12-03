"""数据层：新库结构、旧库迁移与幂等性。"""

import sqlite3

import pytest

import database


def _table_columns(db_path, table: str) -> set[str]:
    with sqlite3.connect(db_path) as conn:
        return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _create_legacy_review_session(db_path, *, with_verdict: bool = False) -> None:
    """创建缺失 verdict / final_report / rounds 的旧版会话表并插入一条记录。"""
    verdict_column = "verdict TEXT," if with_verdict else ""
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            f"""
            CREATE TABLE review_session (
                id                  TEXT PRIMARY KEY,
                title               TEXT NOT NULL,
                file_name           TEXT NOT NULL,
                requirement_content TEXT NOT NULL,
                status              TEXT NOT NULL DEFAULT 'pending',
                {verdict_column}
                create_time         TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO review_session "
            "(id, title, file_name, requirement_content, status, create_time) "
            "VALUES (?, ?, ?, ?, 'pending', ?)",
            ("legacy-1", "旧会话", "旧需求.md", "旧正文", database.now()),
        )


def test_fresh_database_has_session_columns(db):
    columns = _table_columns(db, "review_session")

    assert {"verdict", "final_report", "rounds"} <= columns


def test_legacy_database_is_migrated(isolated_db_path):
    _create_legacy_review_session(isolated_db_path)

    database.init_db()

    assert {"verdict", "final_report", "rounds"} <= _table_columns(
        isolated_db_path, "review_session"
    )
    session = database.get_session("legacy-1")
    assert session is not None
    assert session["title"] == "旧会话"
    assert session["verdict"] is None
    assert session["final_report"] is None
    assert session["rounds"] == 2


def test_init_db_is_idempotent(isolated_db_path):
    _create_legacy_review_session(isolated_db_path)

    database.init_db()
    database.init_db()

    assert {"verdict", "final_report", "rounds"} <= _table_columns(
        isolated_db_path, "review_session"
    )
    assert database.get_session("legacy-1") is not None


def test_migration_does_not_touch_existing_verdict(isolated_db_path):
    _create_legacy_review_session(isolated_db_path, with_verdict=True)
    with sqlite3.connect(isolated_db_path) as conn:
        conn.execute(
            "UPDATE review_session SET verdict = '通过' WHERE id = 'legacy-1'"
        )

    database.init_db()

    session = database.get_session("legacy-1")
    assert session is not None
    assert session["verdict"] == "通过"
    assert session["final_report"] is None
    assert session["rounds"] == 2


def test_review_vote_table_has_expected_columns(db):
    columns = _table_columns(db, "review_vote")

    assert {
        "id",
        "session_id",
        "agent",
        "agent_name",
        "vote",
        "vote_comment",
        "create_time",
    } <= columns


def test_review_vote_indexes_exist(db):
    with sqlite3.connect(db) as conn:
        indexes = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'index' AND tbl_name = 'review_vote'"
            )
        }

    assert "idx_review_vote_session" in indexes
    assert "uq_review_vote_agent" in indexes


def test_vote_unique_per_session_agent(db):
    database.create_session("s-vote-1", "会话 1", "a.md", "正文")
    database.create_session("s-vote-2", "会话 2", "b.md", "正文")

    with database.get_conn() as conn:
        conn.execute(
            "INSERT INTO review_vote "
            "(session_id, agent, agent_name, vote, vote_comment, create_time) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("s-vote-1", "product", "产品经理", "通过", "需求完整", database.now()),
        )

    with pytest.raises(sqlite3.IntegrityError):
        with database.get_conn() as conn:
            conn.execute(
                "INSERT INTO review_vote "
                "(session_id, agent, agent_name, vote, vote_comment, create_time) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("s-vote-1", "product", "产品经理", "不通过", "重复投票", database.now()),
            )

    with database.get_conn() as conn:
        conn.execute(
            "INSERT INTO review_vote "
            "(session_id, agent, agent_name, vote, vote_comment, create_time) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("s-vote-2", "product", "产品经理", "通过", "另一会话可投", database.now()),
        )


def test_review_vote_foreign_key_is_enforced(db):
    with pytest.raises(sqlite3.IntegrityError):
        with database.get_conn() as conn:
            conn.execute(
                "INSERT INTO review_vote "
                "(session_id, agent, agent_name, vote, vote_comment, create_time) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ("missing", "product", "产品经理", "通过", "无会话", database.now()),
            )


def test_init_db_idempotent_with_review_vote(db):
    database.init_db()
    database.init_db()

    with sqlite3.connect(db) as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }

    assert "review_vote" in tables
