"""测试基座：数据库路径按调用解析与临时库隔离。"""

import os
import sqlite3
from pathlib import Path

from src import database


def test_db_path_reads_env_each_call(tmp_path, monkeypatch):
    path_a = tmp_path / "a.db"
    path_b = tmp_path / "b.db"

    monkeypatch.setenv("DB_PATH", str(path_a))
    assert database._db_path() == str(path_a)
    database.init_db()
    database.create_session("s-a", "会话 A", "a.md", "内容 A")
    assert database.get_session("s-a") is not None

    monkeypatch.setenv("DB_PATH", str(path_b))
    assert database._db_path() == str(path_b)
    database.init_db()
    assert database.get_session("s-a") is None
    assert path_a.exists()
    assert path_b.exists()


def test_isolated_db_path_is_autouse(tmp_path):
    current = Path(os.environ["DB_PATH"]).resolve()
    assert current != (Path.cwd() / "review.db").resolve()
    assert tmp_path.resolve() in current.parents


def test_db_path_with_unicode_and_spaces(tmp_path, monkeypatch):
    unicode_dir = tmp_path / "测试 目录"
    unicode_dir.mkdir()
    db_file = unicode_dir / "评审 数据.db"
    monkeypatch.setenv("DB_PATH", str(db_file))

    database.init_db()
    database.create_session("s-unicode", "中文标题", "需求.md", "正文")
    session = database.get_session("s-unicode")

    assert session is not None
    assert session["title"] == "中文标题"
    assert db_file.exists()


def test_db_fixture_initializes_schema(db):
    with sqlite3.connect(db) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert {"review_session", "agent_message", "review_vote"} <= tables
