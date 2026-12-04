"""调度层的调用封装、轮次顺序与历史上下文测试。"""

import pytest

from agent import agent_service, prompts

ROLE_ORDER = ["product", "architect", "tester", "ux"]
ROLE_NAMES = {
    "product": "产品经理",
    "architect": "系统架构师",
    "tester": "测试工程师",
    "ux": "用户体验设计师",
}


# 任务 1：调用封装、角色常量与意见格式化


def test_call_agent_uses_role_system_prompt(monkeypatch):
    captured = {}

    def fake_call_claude(system_prompt, user_prompt):
        captured["system"] = system_prompt
        captured["user"] = user_prompt
        return "  评审意见正文  \n"

    monkeypatch.setattr(agent_service, "call_claude", fake_call_claude)

    result = agent_service.call_agent("ux", "round1", "请评审这份需求")

    assert captured["system"] == prompts.AGENTS["ux"]["system"]
    assert captured["user"] == "请评审这份需求"
    assert result == "评审意见正文"


def test_call_agent_unknown_role_raises_key_error(monkeypatch):
    def fake_call_claude(_system_prompt, _user_prompt):
        raise AssertionError("未知角色不应发起模型调用")

    monkeypatch.setattr(agent_service, "call_claude", fake_call_claude)

    with pytest.raises(KeyError):
        agent_service.call_agent("ceo", "round1", "请评审这份需求")


def test_format_history_order_and_headers():
    messages = [
        {
            "round": 1,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "需求目标清晰，但缺少验收标准。",
        },
        {
            "round": 2,
            "agent": "architect",
            "agent_name": "系统架构师",
            "content": "需要补充容量评估与降级方案。",
        },
        {
            "round": 2,
            "agent": "tester",
            "agent_name": "测试工程师",
            "content": "边界场景仍需明确定义。",
        },
    ]

    text = agent_service.format_history(messages)

    titles = [
        "【第 1 轮 · 产品经理】",
        "【第 2 轮 · 系统架构师】",
        "【第 2 轮 · 测试工程师】",
    ]
    positions = [text.index(title) for title in titles]
    assert positions == sorted(positions)
    for title in titles:
        assert title in text
    for item in messages:
        assert item["content"] in text


def test_reviewer_keys_are_four_reviewers():
    assert agent_service.REVIEWER_KEYS == ROLE_ORDER
    assert agent_service.MODERATOR_KEY == "moderator"
