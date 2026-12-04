"""接口层：评审启动状态机、失败清理与轮次校验。"""

import json
import threading

import pytest
import requests

from src import database
from src.agent import agent_service
from src.agent.agent_service import VOTES_MARKER
from src.api import routes

ROLE_ORDER = ["product", "architect", "tester", "ux"]
ROLE_NAMES = {
    "product": "产品经理",
    "architect": "系统架构师",
    "tester": "测试工程师",
    "ux": "用户体验设计师",
}
REPORT_SECTIONS = ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")
NETWORK_DETAIL = "模型调用失败，请检查网络或 API 配置后重试"
SAVE_DETAIL = "评审结果保存失败，请重试"


def _report() -> str:
    return "\n\n".join(
        f"## {section}\n\n这里是{section}的正文。" for section in REPORT_SECTIONS
    )


def _votes() -> list[dict]:
    return [
        {
            "agent": "product",
            "agent_name": "产品经理",
            "vote": "通过",
            "reason": "需求描述完整",
        },
        {
            "agent": "architect",
            "agent_name": "系统架构师",
            "vote": "有条件通过",
            "reason": "需补充容量方案",
        },
        {
            "agent": "tester",
            "agent_name": "测试工程师",
            "vote": "不通过",
            "reason": "缺少可验证的验收标准",
        },
        {
            "agent": "ux",
            "agent_name": "用户体验设计师",
            "vote": "通过",
            "reason": "用户路径清晰",
        },
    ]


def _output() -> str:
    raw = json.dumps({"votes": _votes()}, ensure_ascii=False)
    return f"{_report()}\n\n{VOTES_MARKER}\n{raw}"


def _result_messages() -> list[dict]:
    return [
        {
            "round": 1,
            "agent": key,
            "agent_name": ROLE_NAMES[key],
            "content": f"{ROLE_NAMES[key]}发言",
        }
        for key in ROLE_ORDER
    ]


def _result() -> dict:
    return {
        "messages": _result_messages(),
        "votes": _votes(),
        "report": _report(),
        "verdict": "有条件通过",
    }


def _create_session(session_id: str = "s-review", content: str = "需求正文") -> None:
    database.create_session(session_id, "评审会话", "需求.md", content)


def _mark_done(session_id: str = "s-done") -> None:
    _create_session(session_id)
    assert database.claim_session(session_id, 2)
    database.save_review_result(session_id, _result())


def _prepare_flow(fake_agent, rounds: int = 2) -> None:
    fake_agent.set_default("round1", "第一轮发言")
    if rounds >= 2:
        fake_agent.set_default("round2", "第二轮发言")
    fake_agent.set_default("report", _output())


def test_start_review_success(client, fake_agent):
    _create_session()
    _prepare_flow(fake_agent)

    response = client.post("/api/review/s-review", json={"rounds": 2})

    assert response.status_code == 200
    body = response.json()
    assert body["session_id"] == "s-review"
    assert body["status"] == "done"
    assert body["verdict"] == "有条件通过"
    assert len(body["messages"]) == 8
    assert len(body["votes"]) == 4
    assert "## 评审最终结论" in body["report"]
    assert len(fake_agent.calls) == 9

    session = database.get_session("s-review")
    assert session is not None
    assert session["status"] == "done"
    assert session["verdict"] == "有条件通过"
    assert "## 评审最终结论" in session["final_report"]
    assert len(database.get_messages("s-review")) == 8
    assert [item["agent"] for item in database.get_votes("s-review")] == ROLE_ORDER


def test_start_missing_session_returns_404(client):
    response = client.post("/api/review/not-exist")

    assert response.status_code == 404
    assert response.json()["detail"] == "会话不存在"


def test_start_missing_document_returns_400(client):
    _create_session("s-empty", content="")

    response = client.post("/api/review/s-empty")

    assert response.status_code == 400
    assert response.json()["detail"] == "会话缺少需求文档"
    assert database.get_session("s-empty")["status"] == "pending"


def test_start_running_returns_409(client):
    _create_session("s-running")
    assert database.claim_session("s-running", 2)

    response = client.post("/api/review/s-running")

    assert response.status_code == 409
    assert "正在评审中" in response.json()["detail"]


def test_start_done_returns_409(client):
    _mark_done("s-done")

    response = client.post("/api/review/s-done")

    assert response.status_code == 409
    assert "已完成评审" in response.json()["detail"]


def test_start_output_error_marks_failed_and_cleans(client, fake_agent):
    _create_session("s-output")
    fake_agent.set_default("round1", "第一轮发言")
    fake_agent.set_default("round2", "第二轮发言")
    fake_agent.queue("report", "moderator", _report())
    fake_agent.queue("report_retry", "moderator", _report())

    response = client.post("/api/review/s-output", json={"rounds": 2})

    assert response.status_code == 502
    assert "投票 JSON 标记" in response.json()["detail"]
    session = database.get_session("s-output")
    assert session["status"] == "failed"
    assert session["final_report"] is None
    assert session["verdict"] is None
    assert database.get_messages("s-output") == []
    assert database.get_votes("s-output") == []
    stages = [call[1] for call in fake_agent.calls]
    assert stages.count("report") == 1
    assert stages.count("report_retry") == 1
    assert stages.count("report_retry") == agent_service.REPORT_RETRY_LIMIT


def test_start_network_error_maps_502(client, fake_agent, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-secret-value")
    _create_session("s-network")
    fake_agent.queue("round1", "product", requests.Timeout("请求超时"))

    response = client.post("/api/review/s-network", json={"rounds": 2})

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail == NETWORK_DETAIL
    assert "Traceback" not in detail
    assert "sk-test-secret-value" not in detail
    assert database.get_session("s-network")["status"] == "failed"
    stages = [call[1] for call in fake_agent.calls]
    assert stages == ["round1"]
    assert "report_retry" not in stages


def test_start_review_timeout_maps_502_and_cleans(client, fake_agent):
    _create_session("s-review-timeout")
    fake_agent.queue(
        "round1",
        "product",
        agent_service.ReviewTimeout("本次评审超过总时长上限 1 秒，已终止"),
    )

    response = client.post("/api/review/s-review-timeout", json={"rounds": 1})

    assert response.status_code == 502
    assert "总时长上限" in response.json()["detail"]
    session = database.get_session("s-review-timeout")
    assert session["status"] == "failed"
    assert session["final_report"] is None
    assert session["verdict"] is None
    assert database.get_messages("s-review-timeout") == []
    assert database.get_votes("s-review-timeout") == []


def test_start_runtime_error_redacts_api_key(client, fake_agent, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-redact-me")
    _create_session("s-redact")
    fake_agent.queue(
        "round1", "product", RuntimeError("鉴权失败 sk-redact-me")
    )

    response = client.post("/api/review/s-redact", json={"rounds": 1})

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert "sk-redact-me" not in detail
    assert "***" in detail
    assert database.get_session("s-redact")["status"] == "failed"
    assert database.get_messages("s-redact") == []
    assert database.get_votes("s-redact") == []


def test_start_missing_api_key_maps_502(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    _create_session("s-nokey")

    response = client.post("/api/review/s-nokey", json={"rounds": 1})

    assert response.status_code == 502
    assert "ANTHROPIC_API_KEY" in response.json()["detail"]
    assert "Traceback" not in response.json()["detail"]
    assert database.get_session("s-nokey")["status"] == "failed"


def test_start_retry_after_failure_completes(client, fake_agent):
    _create_session("s-retry")
    fake_agent.queue("round1", "product", RuntimeError("模型暂时不可用"))

    first = client.post("/api/review/s-retry", json={"rounds": 2})

    assert first.status_code == 502
    assert database.get_session("s-retry")["status"] == "failed"

    fake_agent.reset()
    _prepare_flow(fake_agent)
    second = client.post("/api/review/s-retry", json={"rounds": 2})

    assert second.status_code == 200
    assert len(second.json()["messages"]) == 8
    assert len(database.get_messages("s-retry")) == 8
    assert len(database.get_votes("s-retry")) == 4


def test_start_concurrent_only_one_succeeds(client, monkeypatch):
    _create_session("s-concurrent")
    started = threading.Event()
    release = threading.Event()
    result = _result()

    def blocking_run(document, rounds=2):
        started.set()
        assert release.wait(timeout=5)
        return result

    monkeypatch.setattr(routes, "run_review", blocking_run)
    holder: dict[str, object] = {}

    def first_request():
        holder["response"] = client.post(
            "/api/review/s-concurrent", json={"rounds": 2}
        )

    timer = threading.Timer(5, release.set)
    timer.start()
    thread = threading.Thread(target=first_request)
    thread.start()
    try:
        assert started.wait(timeout=5)
        second = client.post("/api/review/s-concurrent", json={"rounds": 2})
        assert second.status_code == 409
        assert "正在评审中" in second.json()["detail"]
    finally:
        release.set()
        thread.join(timeout=5)
        timer.cancel()

    assert holder["response"].status_code == 200
    session = database.get_session("s-concurrent")
    assert session["status"] == "done"
    assert len(database.get_votes("s-concurrent")) == 4


def test_rounds_defaults_to_two(client, fake_agent):
    _create_session("s-default")
    _prepare_flow(fake_agent)

    response = client.post("/api/review/s-default")

    assert response.status_code == 200
    rounds = [item["round"] for item in response.json()["messages"]]
    assert rounds == [1] * 4 + [2] * 4
    assert len(fake_agent.calls) == 9


def test_rounds_one_skips_debate(client, fake_agent):
    _create_session("s-one")
    fake_agent.set_default("round1", "第一轮发言")
    fake_agent.set_default("report", _output())

    response = client.post("/api/review/s-one", json={"rounds": 1})

    assert response.status_code == 200
    body = response.json()
    assert len(body["messages"]) == 4
    assert [item["round"] for item in body["messages"]] == [1] * 4
    assert len(body["votes"]) == 4
    assert len(fake_agent.calls) == 5


@pytest.mark.parametrize("rounds", [0, -1, 3, 1.5, "abc", True])
def test_rounds_out_of_range_returns_400(client, rounds):
    _create_session("s-bad-rounds")

    response = client.post("/api/review/s-bad-rounds", json={"rounds": rounds})

    assert response.status_code == 400
    assert "rounds" in response.json()["detail"]
    assert database.get_session("s-bad-rounds")["status"] == "pending"


def test_malformed_body_returns_400(client):
    _create_session("s-malformed")

    response = client.post(
        "/api/review/s-malformed",
        content="{这不是合法 JSON",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert "请求参数" in response.json()["detail"]
    assert database.get_session("s-malformed")["status"] == "pending"


def test_start_save_failure_cleanup_error_keeps_502(client, fake_agent, monkeypatch):
    _create_session("s-save")
    _prepare_flow(fake_agent)
    marks: list[str] = []
    original_mark = routes.mark_session_failed

    def failing_clear(session_id):
        raise RuntimeError("清理失败")

    def recording_mark(session_id):
        marks.append(session_id)
        original_mark(session_id)

    def failing_save(session_id, result):
        raise RuntimeError("保存失败")

    monkeypatch.setattr(routes, "save_review_result", failing_save)
    monkeypatch.setattr(routes, "clear_session_results", failing_clear)
    monkeypatch.setattr(routes, "mark_session_failed", recording_mark)

    response = client.post("/api/review/s-save", json={"rounds": 2})

    assert response.status_code == 502
    assert response.json()["detail"] == SAVE_DETAIL
    assert marks == ["s-save"]
    assert database.get_session("s-save")["status"] == "failed"
