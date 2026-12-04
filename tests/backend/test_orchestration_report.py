"""主席报告切分、四段校验、投票复用与结论追加测试。"""

import json

import pytest

from src.agent import agent_service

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


def test_validate_report_sections_accepts_chinese_numbering():
    text = "\n\n".join(
        f"## {number}、{section}\n\n这里是{section}的内容。"
        for number, section in zip(("一", "二", "三", "四"), REPORT_SECTIONS)
    )

    agent_service.validate_report_sections(text)


def test_validate_report_sections_numbered_wrong_order_raises():
    text = (
        "## 一、主要风险清单\n\n风险内容。\n\n"
        "## 二、评审概述\n\n概述内容。\n\n"
        "## 三、优化建议清单\n\n建议内容。\n\n"
        "## 四、投票汇总\n\n汇总内容。"
    )

    with pytest.raises(RuntimeError, match="顺序"):
        agent_service.validate_report_sections(text)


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


# 任务 4：结论追加（投票校验与结论规则由计票规则阶段的测试覆盖）


def _validated_votes() -> tuple[list[dict], str]:
    votes = agent_service.validate_votes({"votes": _votes()})
    return votes, agent_service.compute_verdict(votes)


def test_append_conclusion_contains_verdict_and_counts():
    votes, verdict = _validated_votes()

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
    votes, verdict = _validated_votes()

    result = agent_service.append_conclusion(_report(), votes, verdict)

    assert VOTES_MARKER not in result
    assert '"votes"' not in result


def test_append_conclusion_replaces_model_written_conclusion():
    votes, verdict = _validated_votes()
    report = _report() + "\n\n最终结论：模型自行输出的结论"

    result = agent_service.append_conclusion(report, votes, verdict)

    assert "模型自行输出的结论" not in result
    assert result.count("最终结论：") == 1

