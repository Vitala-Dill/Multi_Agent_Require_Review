"""接口层：会话列表、详情与 Markdown 导出。"""

from src import database
from src.reporting import build_export_markdown

ROLE_ORDER = ["product", "architect", "tester", "ux"]
ROLE_NAMES = {
    "product": "产品经理",
    "architect": "系统架构师",
    "tester": "测试工程师",
    "ux": "用户体验设计师",
}
REPORT_SECTIONS = ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")
VOTES_MARKER = "<!--VOTES_JSON-->"


def _report() -> str:
    return "\n\n".join(
        f"## {section}\n\n这里是{section}的正文。" for section in REPORT_SECTIONS
    )


def _votes(reverse: bool = False) -> list[dict]:
    votes = [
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
    return list(reversed(votes)) if reverse else votes


def _messages() -> list[dict]:
    return [
        {
            "round": round_no,
            "agent": key,
            "agent_name": ROLE_NAMES[key],
            "content": f"第 {round_no} 轮 {ROLE_NAMES[key]} 发言",
        }
        for round_no in (1, 2)
        for key in ROLE_ORDER
    ]


def _create_done(session_id: str = "s-detail", report: str | None = None) -> None:
    database.create_session(session_id, "评审会话", "需求.md", "需求正文")
    assert database.claim_session(session_id, 2)
    database.save_review_result(
        session_id,
        {
            "messages": _messages(),
            "votes": _votes(),
            "report": _report() if report is None else report,
            "verdict": "有条件通过",
        },
    )


def test_list_sessions_includes_verdict(client):
    _create_done("s-list")

    response = client.get("/api/sessions")

    assert response.status_code == 200
    sessions = response.json()["sessions"]
    assert len(sessions) == 1
    item = sessions[0]
    for field in ("id", "title", "file_name", "status", "verdict", "created_at"):
        assert field in item
    assert item["id"] == "s-list"
    assert item["status"] == "done"
    assert item["verdict"] == "有条件通过"


def test_detail_returns_full_meeting(client):
    _create_done("s-detail")

    response = client.get("/api/sessions/s-detail")

    assert response.status_code == 200
    body = response.json()
    assert body["session"]["id"] == "s-detail"
    assert body["session"]["status"] == "done"
    assert body["session"]["verdict"] == "有条件通过"
    assert body["session"]["final_report"] == _report()
    assert body["document"] == "需求正文"
    assert len(body["messages"]) == 8
    assert len(body["votes"]) == 4
    assert [item["agent"] for item in body["votes"]] == ROLE_ORDER


def test_detail_votes_order_is_fixed(client):
    database.create_session("s-order", "顺序会话", "需求.md", "需求正文")
    assert database.claim_session("s-order", 2)
    database.save_review_result(
        "s-order",
        {
            "messages": [],
            "votes": _votes(reverse=True),
            "report": _report(),
            "verdict": "有条件通过",
        },
    )

    response = client.get("/api/sessions/s-order")

    assert response.status_code == 200
    assert [item["agent"] for item in response.json()["votes"]] == ROLE_ORDER


def test_detail_missing_session_returns_404(client):
    response = client.get("/api/sessions/not-exist")

    assert response.status_code == 404
    assert response.json()["detail"] == "会话不存在"


def test_detail_legacy_session_returns_empty_votes(client):
    database.create_session("s-legacy", "旧会话", "旧需求.md", "旧正文")

    response = client.get("/api/sessions/s-legacy")

    assert response.status_code == 200
    body = response.json()
    assert body["session"]["status"] == "pending"
    assert body["session"]["verdict"] is None
    assert body["document"] == "旧正文"
    assert body["messages"] == []
    assert body["votes"] == []


def test_export_returns_markdown_with_filename(client):
    _create_done("s-export")

    response = client.get("/api/sessions/s-export/export")

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert (
        response.headers["content-disposition"]
        == 'attachment; filename="review_s-export.md"'
    )
    expected = build_export_markdown(
        database.get_session("s-export"),
        database.get_messages("s-export"),
        database.get_votes("s-export"),
    )
    assert response.text == expected


def test_export_contains_sections_in_order(client):
    _create_done("s-export-sections")

    text = client.get("/api/sessions/s-export-sections/export").text

    headings = [
        "# 需求评审报告：评审会话",
        "## 会议信息",
        "## 最终结论",
        "## 投票汇总",
        "## 各轮发言",
        "## 最终报告",
        "## 待确认事项与下一步行动",
    ]
    positions = [text.index(heading) for heading in headings]
    assert positions == sorted(positions)


def test_export_missing_session_returns_404(client):
    response = client.get("/api/sessions/not-exist/export")

    assert response.status_code == 404
    assert response.json()["detail"] == "会话不存在"


def test_export_without_report_returns_400(client):
    database.create_session("s-no-report", "未评审", "需求.md", "需求正文")

    response = client.get("/api/sessions/s-no-report/export")

    assert response.status_code == 400
    assert response.json()["detail"] == "该会话尚未生成评审报告"


def test_export_does_not_leak_api_key(client, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-secret-value")
    _create_done("s-export-key")

    response = client.get("/api/sessions/s-export-key/export")

    assert response.status_code == 200
    assert "sk-test-secret-value" not in response.text


def test_export_does_not_contain_votes_marker(client):
    report = f'{_report()}\n\n{VOTES_MARKER}\n{{"votes": []}}'
    _create_done("s-export-marker", report=report)

    response = client.get("/api/sessions/s-export-marker/export")

    assert response.status_code == 200
    assert "VOTES_JSON" not in response.text
    assert '"votes"' not in response.text
