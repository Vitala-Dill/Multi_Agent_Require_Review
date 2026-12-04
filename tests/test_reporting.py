"""报告格式化与 Markdown 导出的纯函数测试。"""

import reporting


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
