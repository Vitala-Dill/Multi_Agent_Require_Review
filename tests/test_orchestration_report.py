"""主席报告切分、四段校验、投票复用与结论追加测试。"""

import json

import pytest

from agent import agent_service

ROLE_ORDER = ["product", "architect", "tester", "ux"]
REPORT_SECTIONS = ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")
VOTES_MARKER = "<!--VOTES_JSON-->"


def _report() -> str:
    return "\n\n".join(
        f"## {section}\n\n这里是{section}的内容。" for section in REPORT_SECTIONS
    )


def _votes() -> list[dict]:
    return [
        {"agent": "product", "vote": "通过", "reason": "需求描述完整"},
        {"agent": "architect", "vote": "有条件通过", "reason": "需补充容量方案"},
        {"agent": "tester", "vote": "不通过", "reason": "缺少可验证的验收标准"},
        {"agent": "ux", "vote": "通过", "reason": "用户路径清晰"},
    ]


def _output(votes: list[dict] | None = None, fenced: bool = False) -> str:
    payload = {"votes": _votes() if votes is None else votes}
    raw = json.dumps(payload, ensure_ascii=False, indent=2)
    if fenced:
        raw = f"```json\n{raw}\n```"
    return f"{_report()}\n\n{VOTES_MARKER}\n{raw}"


# 任务 3：主席报告切分与四段校验


def test_split_returns_report_and_payload():
    report, payload = agent_service.split_moderator_output(_output())

    assert VOTES_MARKER not in report
    for section in REPORT_SECTIONS:
        assert f"## {section}" in report
    assert payload == {"votes": _votes()}


def test_split_missing_marker_raises():
    with pytest.raises(RuntimeError, match="投票 JSON 标记"):
        agent_service.split_moderator_output(_report())


def test_split_duplicate_marker_raises():
    text = f"{_output()}\n{VOTES_MARKER}\n{{\"votes\": []}}"

    with pytest.raises(RuntimeError, match="投票 JSON 标记"):
        agent_service.split_moderator_output(text)


def test_split_invalid_json_raises():
    text = f"{_report()}\n\n{VOTES_MARKER}\n{{这不是合法 JSON"

    with pytest.raises(RuntimeError):
        agent_service.split_moderator_output(text)


def test_split_strips_json_code_fence():
    report, payload = agent_service.split_moderator_output(_output(fenced=True))

    assert payload["votes"] == _votes()
    assert VOTES_MARKER not in report


def test_validate_report_sections_accepts_four():
    agent_service.validate_report_sections(_report())


def test_validate_report_sections_missing_one_raises():
    text = _report().replace("## 优化建议清单", "")

    with pytest.raises(RuntimeError, match="优化建议清单"):
        agent_service.validate_report_sections(text)


def test_validate_report_sections_wrong_order_raises():
    text = (
        "## 主要风险清单\n\n风险内容。\n\n"
        "## 评审概述\n\n概述内容。\n\n"
        "## 优化建议清单\n\n建议内容。\n\n"
        "## 投票汇总\n\n汇总内容。"
    )

    with pytest.raises(RuntimeError, match="顺序"):
        agent_service.validate_report_sections(text)


def test_build_report_prompt_contains_document_and_messages():
    messages = [
        {
            "round": 1,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "产品视角的独特发言",
        },
        {
            "round": 2,
            "agent": "architect",
            "agent_name": "系统架构师",
            "content": "架构视角的独特发言",
        },
    ]

    prompt = agent_service.build_report_prompt("需求文档正文", messages)

    assert "需求文档正文" in prompt
    for item in messages:
        assert item["content"] in prompt
        assert item["agent_name"] in prompt


# 任务 4：投票校验（复用）与结论追加

ROLE_NAMES = {
    "product": "产品经理",
    "architect": "系统架构师",
    "tester": "测试工程师",
    "ux": "用户体验设计师",
}


def _vote_list(values: list[str] | None = None) -> list[dict]:
    values = values or ["通过", "有条件通过", "不通过", "通过"]
    return [
        {
            "agent": agent,
            "vote": vote,
            "reason": f"{ROLE_NAMES[agent]}的具体投票理由",
        }
        for agent, vote in zip(ROLE_ORDER, values)
    ]


def test_validate_votes_accepts_four_in_order():
    votes = agent_service.validate_votes({"votes": _vote_list()})

    assert [item["agent"] for item in votes] == ROLE_ORDER
    assert [item["agent_name"] for item in votes] == [
        ROLE_NAMES[key] for key in ROLE_ORDER
    ]
    assert [item["vote"] for item in votes] == [
        "通过",
        "有条件通过",
        "不通过",
        "通过",
    ]


def test_validate_votes_rejects_wrong_count():
    for count in (3, 5):
        votes = [_vote_list()[index % len(ROLE_ORDER)] for index in range(count)]
        with pytest.raises(RuntimeError, match="4"):
            agent_service.validate_votes({"votes": votes})


def test_validate_votes_rejects_duplicate_agent():
    votes = [
        _vote_list()[0],
        _vote_list()[0],
        _vote_list()[2],
        _vote_list()[3],
    ]

    with pytest.raises(RuntimeError, match="重复"):
        agent_service.validate_votes({"votes": votes})


def test_validate_votes_normalizes_wrong_order():
    votes = list(reversed(_vote_list()))

    normalized = agent_service.validate_votes({"votes": votes})

    assert [item["agent"] for item in normalized] == ROLE_ORDER


def test_validate_votes_rejects_invalid_vote():
    votes = _vote_list()
    votes[0]["vote"] = "弃权"

    with pytest.raises(RuntimeError, match="投票值不合法"):
        agent_service.validate_votes({"votes": votes})


def test_validate_votes_rejects_empty_reason():
    votes = _vote_list()
    votes[0]["reason"] = "   "

    with pytest.raises(RuntimeError, match="理由为空"):
        agent_service.validate_votes({"votes": votes})


def test_validate_votes_rejects_label_only_reason():
    votes = _vote_list()
    votes[0]["reason"] = "通过"

    with pytest.raises(RuntimeError, match="过于简略"):
        agent_service.validate_votes({"votes": votes})


def test_compute_verdict_covers_key_combinations():
    cases = [
        (["通过"] * 4, "通过"),
        (["有条件通过", "通过", "通过", "通过"], "有条件通过"),
        (["有条件通过"] * 4, "有条件通过"),
        (["不通过", "不通过", "通过", "通过"], "不通过"),
        (["不通过", "不通过", "不通过", "通过"], "不通过"),
        (["不通过", "有条件通过", "通过", "通过"], "有条件通过"),
    ]

    for values, expected in cases:
        votes = agent_service.validate_votes({"votes": _vote_list(values)})
        assert agent_service.compute_verdict(votes) == expected


def test_append_conclusion_contains_verdict_and_counts():
    votes = agent_service.validate_votes({"votes": _vote_list()})
    verdict = agent_service.compute_verdict(votes)

    result = agent_service.append_conclusion(_report(), votes, verdict)

    assert result.startswith(_report())
    assert "## 评审最终结论" in result
    assert f"最终结论：{verdict}" in result
    assert "通过 2 票" in result
    assert "有条件通过 1 票" in result
    assert "不通过 1 票" in result
    assert "程序计算依据" in result
    assert "待确认事项" in result
    assert "下一步行动" in result


def test_append_conclusion_does_not_include_raw_json():
    votes = agent_service.validate_votes({"votes": _vote_list()})
    verdict = agent_service.compute_verdict(votes)

    result = agent_service.append_conclusion(_report(), votes, verdict)

    assert VOTES_MARKER not in result
    assert '"votes"' not in result

