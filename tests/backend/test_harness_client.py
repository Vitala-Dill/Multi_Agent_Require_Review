"""测试基座：FastAPI 测试客户端与全局网络守卫。"""

import os
import sqlite3
from pathlib import Path

import pytest
import requests

from src import database


def test_client_serves_docs(client):
    response = client.get("/docs")
    assert response.status_code == 200


def test_network_guard_blocks_requests_post():
    with pytest.raises(AssertionError, match="禁止"):
        requests.post("https://api.anthropic.com/v1/messages", timeout=1)


@pytest.mark.allow_network
def test_network_guard_allows_marked_test():
    with pytest.raises(requests.exceptions.ConnectionError):
        requests.post("http://127.0.0.1:1", timeout=0.2)


def test_client_uses_temporary_database(client):
    database.create_session("s-client", "测试标题", "需求.md", "需求正文")

    with database.get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM review_session WHERE id = ?", ("s-client",)
        ).fetchone()

    assert row is not None
    assert Path(os.environ["DB_PATH"]).exists()
    dev_db = Path.cwd() / "review.db"
    if dev_db.exists():
        with sqlite3.connect(dev_db) as conn:
            leaked = conn.execute(
                "SELECT 1 FROM review_session WHERE id = ?", ("s-client",)
            ).fetchone()
        assert leaked is None
