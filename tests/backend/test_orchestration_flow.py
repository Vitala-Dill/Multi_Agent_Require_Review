"""主席生成、单次重试、完整流程与调用规模验收测试。"""

import json

import pytest
import requests

from src.agent import agent_service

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


def _output_without_section(section: str) -> str:
    report = "\n\n".join(
        f"## {item}\n\n这里是{item}的正文。"
        for item in REPORT_SECTIONS
        if item != section
    )
    raw = json.dumps({"votes": _votes()}, ensure_ascii=False)
    return f"{report}\n\n{VOTES_MARKER}\n{raw}"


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


def test_generate_report_retries_after_invalid_json(fake_agent):
    invalid = f"{_report()}\n\n{VOTES_MARKER}\n{{这不是合法 JSON"
    fake_agent.queue("report", "moderator", invalid)
    fake_agent.queue("report_retry", "moderator", _output())

    result = agent_service.generate_report("需求文档正文", _messages())

    assert len(fake_agent.calls) == 2
    assert [call[1] for call in fake_agent.calls] == ["report", "report_retry"]
    assert result["verdict"] == "有条件通过"


def test_generate_report_retries_after_missing_section(fake_agent):
    fake_agent.queue(
        "report", "moderator", _output_without_section("优化建议清单")
    )
    fake_agent.queue("report_retry", "moderator", _output())

    result = agent_service.generate_report("需求文档正文", _messages())

    assert len(fake_agent.calls) == 2
    assert [call[1] for call in fake_agent.calls] == ["report", "report_retry"]
    assert result["verdict"] == "有条件通过"


def test_generate_report_connection_error_not_retried(fake_agent):
    fake_agent.queue("report", "moderator", requests.ConnectionError("连接失败"))

    with pytest.raises(requests.ConnectionError, match="连接失败"):
        agent_service.generate_report("需求文档正文", _messages())

    assert len(fake_agent.calls) == 1
    assert fake_agent.calls[0][1] == "report"


def test_generate_report_api_key_error_not_retried(fake_agent):
    fake_agent.queue(
        "report",
        "moderator",
        RuntimeError("未配置 ANTHROPIC_API_KEY，请在 .env 中填写后重试"),
    )

    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        agent_service.generate_report("需求文档正文", _messages())

    assert len(fake_agent.calls) == 1
    assert fake_agent.calls[0][1] == "report"


def test_report_prompt_contains_all_messages(fake_agent):
    fake_agent.set_default("report", _output())
    messages = _messages()

    agent_service.generate_report("需求文档正文", messages)

    prompt = fake_agent.calls[0][2]
    assert "需求文档正文" in prompt
    for item in messages:
        assert item["content"] in prompt
        assert item["agent_name"] in prompt


def test_generate_report_reuses_vote_rules(fake_agent, monkeypatch):
    fake_agent.set_default("report", _output())
    calls = {"validate": 0, "verdict": 0}
    original_validate = agent_service.validate_votes
    original_verdict = agent_service.compute_verdict

    def spy_validate(payload):
        calls["validate"] += 1
        return original_validate(payload)

    def spy_verdict(votes):
        calls["verdict"] += 1
        return original_verdict(votes)

    monkeypatch.setattr(agent_service, "validate_votes", spy_validate)
    monkeypatch.setattr(agent_service, "compute_verdict", spy_verdict)

    result = agent_service.generate_report("需求文档正文", _messages())

    assert calls == {"validate": 1, "verdict": 1}
    assert result["verdict"] == original_verdict(result["votes"])



# 任务 6：总流程与调用规模


def _queue_round(fake_agent, stage: str, prefix: str) -> None:
    for key in ROLE_ORDER:
        fake_agent.queue(stage, key, f"{prefix}-{key}")


def _prepare_rounds(fake_agent) -> None:
    _queue_round(fake_agent, "round1", "第一轮")
    _queue_round(fake_agent, "round2", "第二轮")


def _prepare_flow(fake_agent) -> None:
    _prepare_rounds(fake_agent)
    fake_agent.set_default("report", _output())


def test_run_review_standard_flow(fake_agent):
    _prepare_flow(fake_agent)

    result = agent_service.run_review("需求文档正文", rounds=2)

    assert set(result) == {"messages", "votes", "report", "verdict"}
    assert len(result["messages"]) == 8
    assert [item["round"] for item in result["messages"]] == [1] * 4 + [2] * 4
    assert [item["agent"] for item in result["messages"]] == ROLE_ORDER * 2
    assert len(result["votes"]) == 4
    assert result["verdict"] == "有条件通过"
    for section in REPORT_SECTIONS:
        assert f"## {section}" in result["report"]
    assert "## 评审最终结论" in result["report"]
    assert result["report"].count("## ") == 5


def test_run_review_rounds_one_skips_debate(fake_agent):
    _prepare_flow(fake_agent)

    result = agent_service.run_review("需求文档正文", rounds=1)

    assert len(result["messages"]) == 4
    assert [item["round"] for item in result["messages"]] == [1] * 4
    assert len(fake_agent.calls) == 5
    assert [call[1] for call in fake_agent.calls] == ["round1"] * 4 + ["report"]


def test_run_review_rounds_two_call_count_is_nine(fake_agent):
    _prepare_flow(fake_agent)

    agent_service.run_review("需求文档正文", rounds=2)

    assert len(fake_agent.calls) == 9
    assert [call[1] for call in fake_agent.calls] == (
        ["round1"] * 4 + ["round2"] * 4 + ["report"]
    )


def test_run_review_report_retry_adds_call(fake_agent):
    _prepare_rounds(fake_agent)
    fake_agent.queue("report", "moderator", _report())
    fake_agent.queue("report_retry", "moderator", _output())

    result = agent_service.run_review("需求文档正文", rounds=2)

    assert len(fake_agent.calls) == 10
    assert [call[1] for call in fake_agent.calls[-2:]] == [
        "report",
        "report_retry",
    ]
    assert result["verdict"] == "有条件通过"


def test_run_review_report_network_error_not_retried(fake_agent):
    _prepare_rounds(fake_agent)
    fake_agent.queue("report", "moderator", requests.Timeout("请求超时"))

    with pytest.raises(requests.Timeout, match="请求超时"):
        agent_service.run_review("需求文档正文", rounds=2)

    assert len(fake_agent.calls) == 9
    stages = [call[1] for call in fake_agent.calls]
    assert stages.count("report") == 1
    assert "report_retry" not in stages


@pytest.mark.parametrize("rounds", [0, 3])
def test_run_review_invalid_rounds_raises(fake_agent, rounds):
    with pytest.raises(ValueError):
        agent_service.run_review("需求文档正文", rounds=rounds)

    assert fake_agent.calls == []


def test_run_review_failure_propagates_without_result(fake_agent):
    _prepare_rounds(fake_agent)
    fake_agent.queue("report", "moderator", _report())
    fake_agent.queue("report_retry", "moderator", _report())

    returned = None
    with pytest.raises(RuntimeError):
        returned = agent_service.run_review("需求文档正文", rounds=2)

    assert returned is None
    assert len(fake_agent.calls) == 10


def test_run_review_verdict_matches_votes(fake_agent):
    _prepare_flow(fake_agent)

    result = agent_service.run_review("需求文档正文", rounds=2)

    assert result["verdict"] == agent_service.compute_verdict(result["votes"])


# 任务 7：调度层验收


def test_run_review_does_not_access_database(fake_agent, monkeypatch):
    from src import database

    db_calls = []

    def forbidden(*_args, **_kwargs):
        db_calls.append(True)
        raise AssertionError("run_review 不得访问数据库")

    for name in (
        "get_conn",
        "save_message",
        "save_votes",
        "finish_session",
        "claim_session",
        "mark_session_failed",
        "clear_session_results",
    ):
        if hasattr(database, name):
            monkeypatch.setattr(database, name, forbidden)
        if hasattr(agent_service, name):
            monkeypatch.setattr(agent_service, name, forbidden)

    _prepare_flow(fake_agent)

    result = agent_service.run_review("需求文档正文", rounds=2)

    assert db_calls == []
    assert len(result["messages"]) == 8
    assert len(result["votes"]) == 4


def test_run_review_session_persists_results(fake_agent, monkeypatch):
    _prepare_flow(fake_agent)
    saved_messages = []
    saved_votes = []
    finished = []

    monkeypatch.setattr(
        agent_service,
        "get_document",
        lambda _session_id: {"content": "需求文档正文"},
    )
    monkeypatch.setattr(
        agent_service,
        "save_message",
        lambda *args: saved_messages.append(args),
    )
    monkeypatch.setattr(
        agent_service,
        "save_votes",
        lambda session_id, votes: saved_votes.append((session_id, votes)),
    )
    monkeypatch.setattr(
        agent_service,
        "finish_session",
        lambda session_id, report, verdict: finished.append(
            (session_id, report, verdict)
        ),
    )

    result = agent_service.run_review_session("session-1", rounds=2)

    assert len(saved_messages) == 8
    assert [args[1] for args in saved_messages] == [1] * 4 + [2] * 4
    assert len(saved_votes) == 1
    assert saved_votes[0][0] == "session-1"
    assert len(finished) == 1
    assert finished[0][2] == result["verdict"]
    assert "## 评审最终结论" in finished[0][1]


