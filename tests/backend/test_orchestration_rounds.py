"""调度层的调用封装、轮次顺序与历史上下文测试。"""

import pytest

from src.agent import agent_service, prompts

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


# 任务 2：两轮顺序运行器与历史上下文


def _queue_round(fake_agent, stage: str, prefix: str) -> None:
    for key in ROLE_ORDER:
        fake_agent.queue(stage, key, f"{prefix}-{key}")


def _previous_round_one() -> list[dict]:
    return [
        {
            "round": 1,
            "agent": key,
            "agent_name": ROLE_NAMES[key],
            "content": f"第一轮-{key}",
        }
        for key in ROLE_ORDER
    ]


def test_run_round1_produces_four_messages_in_order(fake_agent):
    _queue_round(fake_agent, "round1", "发言")

    messages = agent_service.run_round1("需求文档正文")

    assert [item["agent"] for item in messages] == ROLE_ORDER
    assert [item["round"] for item in messages] == [1, 1, 1, 1]
    assert [item["agent_name"] for item in messages] == [
        ROLE_NAMES[key] for key in ROLE_ORDER
    ]
    assert [item["content"] for item in messages] == [
        f"发言-{key}" for key in ROLE_ORDER
    ]
    assert [call[1] for call in fake_agent.calls] == ["round1"] * 4


def test_run_round1_prompts_contain_document(fake_agent):
    _queue_round(fake_agent, "round1", "发言")

    agent_service.run_round1("需求文档正文")

    assert len(fake_agent.calls) == 4
    assert all("需求文档正文" in call[2] for call in fake_agent.calls)


def test_run_round1_history_grows(fake_agent):
    _queue_round(fake_agent, "round1", "发言")

    agent_service.run_round1("需求文档正文")

    prompts = [call[2] for call in fake_agent.calls]
    assert "你是本轮第一位发言的评审角色" in prompts[0]
    for index in range(1, len(ROLE_ORDER)):
        for earlier in ROLE_ORDER[:index]:
            assert f"发言-{earlier}" in prompts[index]
        assert f"发言-{ROLE_ORDER[index]}" not in prompts[index]


def test_run_round2_includes_round1_and_earlier_this_round(fake_agent):
    previous = _previous_round_one()
    _queue_round(fake_agent, "round2", "第二轮")

    messages = agent_service.run_round2("需求文档正文", previous)

    assert [item["agent"] for item in messages] == ROLE_ORDER
    assert [item["round"] for item in messages] == [2, 2, 2, 2]
    assert [call[1] for call in fake_agent.calls] == ["round2"] * 4

    first_prompt = fake_agent.calls[0][2]
    last_prompt = fake_agent.calls[-1][2]
    for key in ROLE_ORDER:
        assert f"第一轮-{key}" in first_prompt
        assert f"第一轮-{key}" in last_prompt
    for key in ROLE_ORDER[:3]:
        assert f"第二轮-{key}" in last_prompt
    assert "第二轮-ux" not in last_prompt


def test_round_runner_propagates_failure(fake_agent):
    fake_agent.queue("round1", "product", "正常意见")
    fake_agent.queue("round1", "architect", RuntimeError("模型调用失败"))

    with pytest.raises(RuntimeError, match="模型调用失败"):
        agent_service.run_round1("需求文档正文")

    assert len(fake_agent.calls) == 2


def test_on_message_called_per_message(fake_agent):
    _queue_round(fake_agent, "round1", "发言")
    seen = []
    snapshots = []

    def on_message(item):
        seen.append(item)
        snapshots.append(len(seen))

    returned = agent_service.run_round1("需求文档正文", on_message=on_message)

    assert snapshots == [1, 2, 3, 4]
    assert [item["agent"] for item in seen] == ROLE_ORDER
    assert seen == returned

