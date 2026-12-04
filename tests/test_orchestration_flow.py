"""主席生成、单次重试、完整流程与调用规模验收测试。"""

import json

import pytest
import requests

from agent import agent_service

ROLE_ORDER = ["product", "architect", "tester", "ux"]
REPORT_SECTIONS = ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")
VOTES_MARKER = "<!--VOTES_JSON-->"


def _report() -> str:
    return "\n\n".join(
        f"## {section}\n\n这里是{section}的正文。" for section in REPORT_SECTIONS
    )


def _votes() -> list[dict]:
    return [
        {"agent": "product", "vote": "通过", "reason": "需求描述完整"},
        {"agent": "architect", "vote": "有条件通过", "reason": "需补充容量方案"},
        {"agent": "tester", "vote": "不通过", "reason": "缺少可验证的验收标准"},
        {"agent": "ux", "vote": "通过", "reason": "用户路径清晰"},
    ]


def _output(votes: list[dict] | None = None) -> str:
    payload = {"votes": _votes() if votes is None else votes}
    raw = json.dumps(payload, ensure_ascii=False, indent=2)
    return f"{_report()}\n\n{VOTES_MARKER}\n{raw}"


def _messages() -> list[dict]:
    return [
        {
            "round": 1,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "第一轮产品经理发言",
        },
        {
            "round": 1,
            "agent": "architect",
            "agent_name": "系统架构师",
            "content": "第一轮系统架构师发言",
        },
        {
            "round": 2,
            "agent": "tester",
            "agent_name": "测试工程师",
            "content": "第二轮测试工程师发言",
        },
        {
            "round": 2,
            "agent": "ux",
            "agent_name": "用户体验设计师",
            "content": "第二轮用户体验设计师发言",
        },
    ]


# 任务 5：主席调用与单次重试


def test_generate_report_success_first_try(fake_agent):
    fake_agent.set_default("report", _output())

    result = agent_service.generate_report("需求文档正文", _messages())

    assert set(result) == {"report", "votes", "verdict"}
    assert len(result["votes"]) == 4
    assert result["verdict"] == "有条件通过"
    assert VOTES_MARKER not in result["report"]
    assert "## 评审最终结论" in result["report"]
    assert len(fake_agent.calls) == 1
    assert fake_agent.calls[0][0] == "moderator"
    assert fake_agent.calls[0][1] == "report"


def test_generate_report_retries_after_missing_marker(fake_agent):
    fake_agent.queue("report", "moderator", _report())
    fake_agent.queue("report_retry", "moderator", _output())

    result = agent_service.generate_report("需求文档正文", _messages())

    assert len(fake_agent.calls) == 2
    assert [call[1] for call in fake_agent.calls] == ["report", "report_retry"]
    assert result["verdict"] == "有条件通过"


def test_generate_report_retries_after_invalid_votes(fake_agent):
    fake_agent.queue("report", "moderator", _output(_votes()[:3]))
    fake_agent.queue("report_retry", "moderator", _output())

    result = agent_service.generate_report("需求文档正文", _messages())

    assert len(fake_agent.calls) == 2
    assert [call[1] for call in fake_agent.calls] == ["report", "report_retry"]
    assert len(result["votes"]) == 4


def test_generate_report_fails_after_two_invalid(fake_agent):
    fake_agent.queue("report", "moderator", _report())
    fake_agent.queue("report_retry", "moderator", _report())

    with pytest.raises(RuntimeError, match="投票 JSON 标记"):
        agent_service.generate_report("需求文档正文", _messages())

    assert len(fake_agent.calls) == 2
    assert [call[1] for call in fake_agent.calls] == ["report", "report_retry"]


def test_generate_report_network_error_not_retried(fake_agent):
    fake_agent.queue("report", "moderator", requests.Timeout("请求超时"))

    with pytest.raises(requests.Timeout, match="请求超时"):
        agent_service.generate_report("需求文档正文", _messages())

    assert len(fake_agent.calls) == 1


def test_report_prompt_contains_all_messages(fake_agent):
    fake_agent.set_default("report", _output())
    messages = _messages()

    agent_service.generate_report("需求文档正文", messages)

    prompt = fake_agent.calls[0][2]
    assert "需求文档正文" in prompt
    for item in messages:
        assert item["content"] in prompt
        assert item["agent_name"] in prompt
