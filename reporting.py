"""评审报告的 Markdown 格式化与导出。

纯函数模块：不调用模型、不读写数据库、不修改传入对象。
"""

from agent.agent_service import REVIEWER_KEYS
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
