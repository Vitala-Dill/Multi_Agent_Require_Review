"""评审报告的 Markdown 格式化与导出。

纯函数模块：不调用模型、不读写数据库、不修改传入对象。
"""

from src.agent.agent_service import REVIEWER_KEYS, VOTE_OPTIONS, VOTES_MARKER
from src.agent.prompts import AGENTS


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


def _section(title: str, body: str) -> str:
    return f"## {title}\n\n{body}".rstrip()


def _sanitize_report(text: str | None) -> str:
    """移除报告中的投票 JSON 标记与 JSON 块，避免导出暴露机器数据。"""
    if not text:
        return ""

    marker_index = text.find(VOTES_MARKER)
    if marker_index != -1:
        text = text[:marker_index]
    else:
        # 兼容未带标记但残留 votes JSON 的旧数据。
        quote_index = text.rfind('"votes"')
        if quote_index != -1:
            brace_index = text.rfind("{", 0, quote_index)
            if brace_index != -1:
                text = text[:brace_index]
    return text.strip()


def _format_messages(messages: list[dict]) -> str:
    if not messages:
        return "无发言记录"

    ordered = sorted(messages, key=lambda item: item.get("round", 0))
    blocks = [
        f"### 第 {item.get('round')} 轮 · {item.get('agent_name', '')}\n\n"
        f"{item.get('content', '')}"
        for item in ordered
    ]
    return "\n\n".join(blocks)


def _derive_rounds(messages: list[dict]) -> int:
    """轮数取发言中的最大 round；没有发言时为 0，避免空迭代异常。"""
    return max((item.get("round") or 0 for item in messages), default=0)


def _derive_roles(messages: list[dict]) -> str:
    """参与角色按固定评审顺序从实际发言中推导；没有发言时返回“无”。"""
    present = {item.get("agent") for item in messages}
    names = [AGENTS[key]["name"] for key in REVIEWER_KEYS if key in present]
    return "、".join(names) or "无"


def build_export_markdown(
    session: dict, messages: list[dict], votes: list[dict]
) -> str:
    """按 PRD §8.4 的固定顺序生成完整 Markdown 评审报告。"""
    verdict = (session.get("verdict") or "").strip()
    verdict_label = verdict or "未生成（旧会话）"
    if votes:
        conclusion = format_conclusion_summary(votes, verdict_label)
    else:
        conclusion = f"**最终结论：{verdict_label}**\n\n无投票记录"

    roles = _derive_roles(messages)
    rounds = _derive_rounds(messages)
    meeting_info = "\n".join(
        [
            f"- 会话 ID：{session.get('id', '')}",
            f"- 源文件：{session.get('file_name', '')}",
            f"- 创建时间：{session.get('created_at', '')}",
            f"- 结论：{verdict_label}",
            f"- 参与角色：{roles}",
            f"- 轮数：{rounds}",
        ]
    )

    report = _sanitize_report(session.get("final_report")) or "未生成评审报告"
    if report == "未生成评审报告":
        next_steps = "本次评审未生成最终报告，暂无可提取的待确认事项与下一步行动。"
    else:
        next_steps = (
            "- 待确认事项：最终报告中各位评审提出但尚未确认的问题。\n"
            "- 下一步行动：由产品经理汇总确认并更新需求文档；如需复审，可重新发起评审。"
        )

    sections = [
        f"# 需求评审报告：{session.get('title', '')}\n\n"
        f"## 会议信息\n\n{meeting_info}",
        _section("最终结论", conclusion),
        _section("投票汇总", format_vote_table(votes)),
        _section("各轮发言", _format_messages(messages)),
        _section("最终报告", report),
        _section("待确认事项与下一步行动", next_steps),
    ]
    return "\n\n".join(sections).rstrip() + "\n"
