"""pytest 共享夹具：临时数据库隔离、模型替身、测试客户端与网络守卫。"""

import requests
import pytest


@pytest.fixture(autouse=True)
def isolated_db_path(tmp_path, monkeypatch):
    """每个用例使用独立的临时数据库文件，结束后自动恢复环境变量。"""
    path = tmp_path / "review_test.db"
    monkeypatch.setenv("DB_PATH", str(path))
    return path


@pytest.fixture
def db(isolated_db_path):
    """初始化临时库并返回其路径。"""
    from src import database

    database.init_db()
    return str(isolated_db_path)


@pytest.fixture
def fake_agent(monkeypatch):
    """把 agent.agent_service.call_agent 替换为可编程替身。"""
    from src.agent import agent_service

    from tests.fakes import FakeAgent

    fake = FakeAgent()
    monkeypatch.setattr(agent_service, "call_agent", fake, raising=False)
    yield fake
    fake.reset()


@pytest.fixture(autouse=True)
def no_network(request, monkeypatch):
    """默认禁止 requests 发起真实网络请求；标记 allow_network 的用例例外。"""
    if request.node.get_closest_marker("allow_network"):
        return

    def blocked(*_args, **_kwargs):
        raise AssertionError("测试中禁止真实网络请求")

    monkeypatch.setattr(requests, "post", blocked)


@pytest.fixture
def client(db):
    """以上下文管理器启动 TestClient，触发 lifespan 中的 init_db()。"""
    from fastapi.testclient import TestClient

    from src import main

    with TestClient(main.app) as test_client:
        yield test_client

