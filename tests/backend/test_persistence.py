"""重启后的持久化与失败清理测试。"""

from fastapi.testclient import TestClient

from src import database
from src import main

ROLES = [
    ("product", "产品经理"),
    ("architect", "系统架构师"),
    ("tester", "测试工程师"),
    ("ux", "用户体验设计师"),
]


def _seed_done(session_id: str) -> None:
    database.init_db()
    database.create_session(session_id, "持久化会话", "persist.md", "需求正文")
    assert database.claim_session(session_id, 2)
    messages = [
        {
            "round": 1,
            "agent": agent,
            "agent_name": name,
            "content": f"{name}的发言 <script>alert(1)</script>",
        }
        for agent, name in ROLES
    ]
    votes = [
        {
            "agent": agent,
            "agent_name": name,
            "vote": "通过",
            "reason": f"{name}认为需求可进入开发",
        }
        for agent, name in ROLES
    ]
    database.save_review_result(
        session_id,
        {
            "messages": messages,
            "votes": votes,
            "report": "## 评审概述\n\n通过。\n\n## 评审最终结论\n\n最终结论：通过",
            "verdict": "通过",
        },
    )


def test_done_session_survives_client_restart():
    _seed_done("persist-done")

    with TestClient(main.app) as first:
        listing = first.get("/api/sessions")
        detail = first.get("/api/sessions/persist-done")
        export = first.get("/api/sessions/persist-done/export")
        assert listing.status_code == 200
        assert detail.status_code == 200
        assert export.status_code == 200

    with TestClient(main.app) as second:
        assert second.get("/api/sessions").json()["sessions"][0]["id"] == "persist-done"
        detail = second.get("/api/sessions/persist-done").json()
        assert detail["session"]["status"] == "done"
        assert detail["session"]["verdict"] == "通过"
        assert len(detail["messages"]) == 4
        assert len(detail["votes"]) == 4
        again = second.get("/api/sessions/persist-done/export")
        assert again.status_code == 200
        assert again.text == export.text


def test_failed_session_cleanup_survives_restart(fake_agent):
    database.init_db()
    database.create_session("persist-failed", "失败会话", "failed.md", "需求正文")
    fake_agent.queue("round1", "product", RuntimeError("模型暂时不可用"))

    with TestClient(main.app) as first:
        response = first.post("/api/review/persist-failed", json={"rounds": 2})
        assert response.status_code == 502

    with TestClient(main.app) as second:
        detail = second.get("/api/sessions/persist-failed").json()
        assert detail["session"]["status"] == "failed"
        assert detail["session"]["final_report"] is None
        assert detail["session"]["verdict"] is None
        assert detail["messages"] == []
        assert detail["votes"] == []
        assert second.get("/api/sessions/persist-failed/export").status_code == 400
