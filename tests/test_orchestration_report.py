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
