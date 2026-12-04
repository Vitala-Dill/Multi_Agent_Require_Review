"""真实 DeepSeek 端到端用例，默认跳过。

运行方式：
    RUN_REAL_E2E=1 python -m pytest tests/test_e2e_deepseek.py -q

该用例会发起真实网络请求并产生费用，只用于人工验收，不进入默认回归。
"""

import os

import pytest

REPORT_SECTIONS = ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")
ROLE_ORDER = ["product", "architect", "tester", "ux"]

pytestmark = [
    pytest.mark.allow_network,
    pytest.mark.skipif(
        os.getenv("RUN_REAL_E2E") != "1",
        reason="设置 RUN_REAL_E2E=1 才会调用真实 DeepSeek 模型",
    ),
]

MEETING_MINUTES = """# 产品评审会议纪要

## 会议背景

团队计划上线多智能体需求评审系统，由四位专家依次陈述并进行一轮交叉辩论，
评审主席汇总问题、模拟四位专家投票并输出报告。

## 已确认事项

1. 评审接口同步执行，成功返回完整结果。
2. 会话状态为 pending、running、done、failed。
3. 文档正文上限默认为 30000 字符。

## 待确认风险

1. 并发启动时必须只允许一个请求成功。
2. 模型输出格式错误时需要有限重试，不能无限循环。
3. 评审失败后必须清理半成品并允许重试。
"""


def test_real_deepseek_review_rounds_one(client):
    upload = client.post(
        "/api/upload",
        files={"file": ("e2e_meeting.md", MEETING_MINUTES.encode("utf-8"), "text/markdown")},
    )
    assert upload.status_code == 200, upload.text
    session_id = upload.json()["session_id"]

    response = client.post(f"/api/review/{session_id}", json={"rounds": 1})
    assert response.status_code == 200, response.text

    body = response.json()
    assert body["status"] == "done"
    assert [item["agent"] for item in body["messages"]] == ROLE_ORDER
    assert {item["round"] for item in body["messages"]} == {1}
    assert [vote["agent"] for vote in body["votes"]] == ROLE_ORDER
    assert body["verdict"] in {"通过", "有条件通过", "不通过"}
    for section in REPORT_SECTIONS:
        assert section in body["report"]
    assert "评审最终结论" in body["report"]
    assert "<!--VOTES_JSON-->" not in body["report"]

    detail = client.get(f"/api/sessions/{session_id}")
    assert detail.status_code == 200
    assert detail.json()["session"]["status"] == "done"

    export = client.get(f"/api/sessions/{session_id}/export")
    assert export.status_code == 200
    assert "评审最终结论" in export.text
