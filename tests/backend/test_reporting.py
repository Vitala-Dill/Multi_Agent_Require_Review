"""报告格式化与 Markdown 导出的纯函数测试。"""

import copy

from src import reporting


def _votes() -> list[dict]:
    return [
        {
            "agent": "product",
            "agent_name": "产品经理",
            "vote": "通过",
            "reason": "需求完整",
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
            "reason": "缺少验收标准",
        },
        {
            "agent": "ux",
            "agent_name": "用户体验设计师",
            "vote": "通过",
            "reason": "用户路径清晰",
        },
    ]


def test_escape_cell_escapes_pipe_and_newline():
    assert reporting.escape_cell("a|b\nc") == "a\\|b<br>c"


def test_escape_cell_none_is_empty_string():
    assert reporting.escape_cell(None) == ""


def test_format_vote_table_has_three_columns_and_four_rows():
    lines = reporting.format_vote_table(_votes()).splitlines()

    assert lines[0] == "| 专家 | 投票 | 理由 |"
    assert len(lines[2:]) == 4
    assert [line.split("|")[1].strip() for line in lines[2:]] == [
        "产品经理",
        "系统架构师",
        "测试工程师",
        "用户体验设计师",
    ]


def test_format_vote_table_keeps_chinese_vote_options():
    table = reporting.format_vote_table(_votes())

    assert "| 产品经理 | 通过 | 需求完整 |" in table
    assert "| 系统架构师 | 有条件通过 | 需补充容量方案 |" in table
    assert "| 测试工程师 | 不通过 | 缺少验收标准 |" in table
    assert "| 用户体验设计师 | 通过 | 用户路径清晰 |" in table


def test_format_vote_table_escapes_reason_cell():
    votes = _votes()
    votes[0]["reason"] = "含|竖线\n换行"

    table = reporting.format_vote_table(votes)

    assert "含\\|竖线<br>换行" in table
    assert "含|竖线" not in table


def test_format_vote_table_without_votes_returns_notice():
    assert reporting.format_vote_table([]) == "无投票记录"


def test_conclusion_summary_keeps_verdict_verbatim():
    votes = _votes()
    for item in votes:
        item["vote"] = "通过"

    summary = reporting.format_conclusion_summary(votes, "不通过")

    assert "**最终结论：不通过**" in summary


def test_conclusion_summary_counts_three_vote_types():
    votes = _votes()
    votes[0]["vote"] = "通过"
    votes[1]["vote"] = "有条件通过"
    votes[2]["vote"] = "有条件通过"
    votes[3]["vote"] = "不通过"

    summary = reporting.format_conclusion_summary(votes, "有条件通过")

    assert "通过 1 票 / 有条件通过 2 票 / 不通过 1 票" in summary


def test_conclusion_summary_states_program_calculation():
    summary = reporting.format_conclusion_summary(_votes(), "有条件通过")

    assert "结论由程序根据 4 张票按固定规则计算，模型不得改写" in summary


def test_conclusion_summary_without_votes_returns_notice():
    assert reporting.format_conclusion_summary([], "通过") == "无投票记录"


def _session(**overrides) -> dict:
    session = {
        "id": "sess-123",
        "title": "需求评审示例",
        "file_name": "req.md",
        "created_at": "2026-12-04T08:00:00+00:00",
        "status": "done",
        "verdict": "有条件通过",
        "final_report": "## 评审概述\n\n主席汇总的风险与建议正文。",
        "rounds": 2,
    }
    session.update(overrides)
    return session


def _messages() -> list[dict]:
    return [
        {
            "round": 1,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "第一轮产品意见",
        },
        {
            "round": 1,
            "agent": "architect",
            "agent_name": "系统架构师",
            "content": "第一轮架构意见",
        },
        {
            "round": 2,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "第二轮产品意见",
        },
        {
            "round": 2,
            "agent": "tester",
            "agent_name": "测试工程师",
            "content": "第二轮测试意见",
        },
        {
            "round": 2,
            "agent": "ux",
            "agent_name": "用户体验设计师",
            "content": "第二轮体验意见",
        },
    ]


def test_build_export_markdown_has_six_sections_in_order():
    text = reporting.build_export_markdown(_session(), _messages(), _votes())

    headings = [
        "# 需求评审报告：需求评审示例",
        "## 会议信息",
        "## 最终结论",
        "## 投票汇总",
        "## 各轮发言",
        "## 最终报告",
        "## 待确认事项与下一步行动",
    ]
    positions = [text.index(heading) for heading in headings]

    assert positions == sorted(positions)


def test_build_export_markdown_includes_meeting_info():
    text = reporting.build_export_markdown(_session(), _messages(), _votes())

    assert "- 会话 ID：sess-123" in text
    assert "- 源文件：req.md" in text
    assert "- 创建时间：2026-12-04T08:00:00+00:00" in text
    assert "- 结论：有条件通过" in text
    assert "- 参与角色：产品经理、系统架构师、测试工程师、用户体验设计师" in text
    assert "- 轮数：2" in text


def test_build_export_markdown_derives_rounds_from_messages():
    session = _session(rounds=99)

    text = reporting.build_export_markdown(session, _messages(), _votes())

    assert "- 轮数：2" in text
    assert "- 轮数：99" not in text


def test_build_export_markdown_derives_roles_from_messages():
    messages = [
        {
            "round": 1,
            "agent": "tester",
            "agent_name": "测试工程师",
            "content": "测试意见",
        },
        {
            "round": 1,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "产品意见",
        },
        {
            "round": 2,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "产品补充",
        },
    ]

    text = reporting.build_export_markdown(_session(), messages, _votes())

    roles_line = next(
        line for line in text.splitlines() if line.startswith("- 参与角色：")
    )
    assert roles_line == "- 参与角色：产品经理、测试工程师"


def test_build_export_markdown_empty_messages_has_safe_rounds_and_roles():
    text = reporting.build_export_markdown(_session(), [], [])

    assert "- 轮数：0" in text
    assert "- 参与角色：无" in text


def test_build_export_markdown_includes_vote_table():
    votes = _votes()

    text = reporting.build_export_markdown(_session(), _messages(), votes)

    assert reporting.format_vote_table(votes) in text


def test_build_export_markdown_includes_all_messages_in_round_order():
    messages = _messages()

    text = reporting.build_export_markdown(_session(), messages, _votes())

    for item in messages:
        assert item["content"] in text
    assert "### 第 1 轮 · 产品经理" in text
    assert "### 第 2 轮 · 用户体验设计师" in text
    assert text.index("第一轮产品意见") < text.index("第二轮产品意见")


def test_build_export_markdown_keeps_final_report_verbatim():
    session = _session()

    text = reporting.build_export_markdown(session, _messages(), _votes())

    assert session["final_report"] in text


def test_build_export_markdown_handles_old_session():
    session = _session(verdict="", final_report="")

    text = reporting.build_export_markdown(session, [], [])

    assert "**最终结论：未生成（旧会话）**" in text
    assert "无投票记录" in text
    assert "未生成评审报告" in text


def test_build_export_markdown_drops_votes_json_block():
    session = _session(
        final_report='## 评审概述\n\n正文\n\n<!--VOTES_JSON-->\n{"votes": []}'
    )

    text = reporting.build_export_markdown(session, _messages(), _votes())

    assert "VOTES_JSON" not in text
    assert '"votes"' not in text
    assert "正文" in text


def test_build_export_markdown_does_not_leak_api_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-secret-value")

    text = reporting.build_export_markdown(_session(), _messages(), _votes())

    assert "sk-test-secret-value" not in text


def test_build_export_markdown_does_not_mutate_inputs():
    session = _session()
    messages = _messages()
    votes = _votes()
    original = copy.deepcopy((session, messages, votes))

    reporting.build_export_markdown(session, messages, votes)

    assert (session, messages, votes) == original
