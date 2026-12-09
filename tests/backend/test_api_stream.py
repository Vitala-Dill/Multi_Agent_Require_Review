"""流式评审接口：SSE 事件、token 合并、失败清理与状态码。"""

import json

from src import database
from src.api import routes

ROLE_NAMES = {
    "product": "产品经理",
    "architect": "系统架构师",
    "tester": "测试工程师",
    "ux": "用户体验设计师",
}


def _report() -> str:
    return "\n\n".join(
        f"## {section}\n\n这里是{section}的正文。"
        for section in ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")
    )


def _votes() -> list[dict]:
    return [
        {"agent": "product", "agent_name": "产品经理", "vote": "通过", "reason": "完整"},
        {
            "agent": "architect",
            "agent_name": "系统架构师",
            "vote": "有条件通过",
            "reason": "补充容量方案",
        },
        {
            "agent": "tester",
            "agent_name": "测试工程师",
            "vote": "不通过",
            "reason": "验收标准不足",
        },
        {"agent": "ux", "agent_name": "用户体验设计师", "vote": "通过", "reason": "路径清晰"},
    ]


def _messages() -> list[dict]:
    return [
        {
            "round": 1,
            "agent": key,
            "agent_name": ROLE_NAMES[key],
            "content": f"{ROLE_NAMES[key]}发言",
        }
        for key in ("product", "architect", "tester", "ux")
    ]


def _result() -> dict:
    return {
        "messages": _messages(),
        "votes": _votes(),
        "report": _report(),
        "verdict": "有条件通过",
    }


def _create_session(session_id: str = "s-stream") -> None:
    database.create_session(session_id, "流式评审", "需求.md", "需求正文")


def _parse_events(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        event = "message"
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((event, json.loads("\n".join(data_lines))))
    return events


def test_stream_review_emits_agent_tokens_messages_and_done(client, monkeypatch):
    _create_session()

    def fake_run_review(
        document, rounds=2, on_message=None, on_start=None, on_token=None
    ):
        on_start("product", "round1")
        on_token("product", "round1", "你")
        on_token("product", "round1", "好")
        on_message(
            {
                "round": 1,
                "agent": "product",
                "agent_name": "产品经理",
                "content": "你好",
            }
        )
        on_start("moderator", "report")
        return _result()

    monkeypatch.setattr(routes, "run_review", fake_run_review)

    response = client.post("/api/review/s-stream/stream", json={"rounds": 2})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _parse_events(response.text)
    names = [name for name, _ in events]
    assert "agent_start" in names
    assert "delta" in names
    assert "message" in names
    assert "phase" in names
    assert names[-1] == "done"

    delta = next(data for name, data in events if name == "delta")
    assert delta["text"] == "你好"
    done = events[-1][1]
    assert done["status"] == "done"
    assert done["verdict"] == "有条件通过"
    assert len(done["votes"]) == 4

    session = database.get_session("s-stream")
    assert session["status"] == "done"
    assert session["verdict"] == "有条件通过"
    assert len(database.get_votes("s-stream")) == 4


def test_stream_review_streams_report_but_hides_votes_json(client, monkeypatch):
    _create_session("s-stream-report")
    report = _report()
    payload = report + routes.VOTES_MARKER + json.dumps(
        {"votes": _votes()}, ensure_ascii=False
    )

    def fake_run_review(
        document, rounds=2, on_message=None, on_start=None, on_token=None
    ):
        on_start("moderator", "report")
        # 按 11 字符切片，确保投票标记被拆到多个 token 中。
        for index in range(0, len(payload), 11):
            on_token("moderator", "report", payload[index : index + 11])
        return _result()

    monkeypatch.setattr(routes, "run_review", fake_run_review)

    response = client.post(
        "/api/review/s-stream-report/stream", json={"rounds": 2}
    )

    events = _parse_events(response.text)
    names = [name for name, _ in events]
    assert "report_reset" in names
    assert names.index("report_reset") < names.index("phase")
    assert names.index("phase") < names.index("report_delta")

    streamed = "".join(
        data["text"] for name, data in events if name == "report_delta"
    )
    assert streamed == report
    assert routes.VOTES_MARKER not in streamed
    assert '"votes"' not in streamed
    assert '"agent"' not in streamed


def test_stream_review_error_event_marks_failed(client, monkeypatch):
    _create_session("s-stream-error")

    def failing_run_review(
        document, rounds=2, on_message=None, on_start=None, on_token=None
    ):
        raise RuntimeError("模型暂时不可用")

    monkeypatch.setattr(routes, "run_review", failing_run_review)

    response = client.post("/api/review/s-stream-error/stream", json={"rounds": 2})

    assert response.status_code == 200
    events = _parse_events(response.text)
    error = next(data for name, data in events if name == "error")
    assert error["detail"] == "模型暂时不可用"
    session = database.get_session("s-stream-error")
    assert session["status"] == "failed"
    assert session["final_report"] is None
    assert database.get_messages("s-stream-error") == []
    assert database.get_votes("s-stream-error") == []


def test_stream_review_network_error_uses_fixed_detail(client, monkeypatch):
    _create_session("s-stream-network")

    def failing_run_review(
        document, rounds=2, on_message=None, on_start=None, on_token=None
    ):
        import requests

        raise requests.Timeout("上游超时")

    monkeypatch.setattr(routes, "run_review", failing_run_review)

    response = client.post(
        "/api/review/s-stream-network/stream", json={"rounds": 1}
    )

    events = _parse_events(response.text)
    error = next(data for name, data in events if name == "error")
    assert error["detail"] == "模型调用失败，请检查网络或 API 配置后重试"
    assert database.get_session("s-stream-network")["status"] == "failed"


def test_stream_review_running_returns_409(client):
    _create_session("s-stream-running")
    assert database.claim_session("s-stream-running", 2)

    response = client.post(
        "/api/review/s-stream-running/stream", json={"rounds": 2}
    )

    assert response.status_code == 409
    assert "正在评审中" in response.json()["detail"]


def test_stream_review_done_returns_409(client):
    _create_session("s-stream-done")
    assert database.claim_session("s-stream-done", 2)
    database.save_review_result("s-stream-done", _result())

    response = client.post("/api/review/s-stream-done/stream", json={"rounds": 2})

    assert response.status_code == 409
    assert "已完成评审" in response.json()["detail"]


def test_stream_review_rounds_validation(client):
    _create_session("s-stream-rounds")

    response = client.post(
        "/api/review/s-stream-rounds/stream", json={"rounds": 3}
    )

    assert response.status_code == 400
    assert "rounds" in response.json()["detail"]
    assert database.get_session("s-stream-rounds")["status"] == "pending"
