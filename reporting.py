"""评审报告的 Markdown 格式化与导出。

纯函数模块：不调用模型、不读写数据库、不修改传入对象。
"""

from agent.agent_service import REVIEWER_KEYS, VOTE_OPTIONS
from agent.prompts import AGENTS


def escape_cell(text) -> str:
    """转义 Markdown 表格单元格：竖线加反斜杠，换行转 <br>，None 视为空串。"""
    if text is None:
        return ""
    value = str(text).strip()
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return value.replace("|", "\\|").replace("\n", "<br>")


def format_vote_table(votes: list[dict]) -> str:
    """按固定角色顺序生成投票汇总表；没有投票时返回说明文字。"""
    if not votes:
        return "无投票记录"

    by_agent = {item.get("agent"): item for item in votes}
    lines = [
        "| 专家 | 投票 | 理由 |",
        "| --- | --- | --- |",
    ]
    for key in REVIEWER_KEYS:
        item = by_agent.get(key)
        if not item:
            continue
        name = item.get("agent_name") or AGENTS[key]["name"]
        lines.append(
            f"| {name} | {escape_cell(item.get('vote'))} | "
            f"{escape_cell(item.get('reason'))} |"
        )
    return "\n".join(lines)


def format_conclusion_summary(votes: list[dict], verdict: str) -> str:
    """输出结论与三种票型数量；结论原样展示，不重新推导。"""
    if not votes:
        return "无投票记录"

    counts = {
        option: sum(1 for item in votes if item.get("vote") == option)
        for option in VOTE_OPTIONS
    }
    return "\n".join(
        [
            f"**最终结论：{verdict}**",
            "",
            f"通过 {counts['通过']} 票 / 有条件通过 {counts['有条件通过']} 票 / "
            f"不通过 {counts['不通过']} 票",
            "",
            "结论由程序根据 4 张票按固定规则计算，模型不得改写",
        ]
    )
