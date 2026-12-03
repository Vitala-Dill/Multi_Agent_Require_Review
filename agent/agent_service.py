"""Agent 调度、Claude API 调用与辩论流程。"""

import os

import requests
from dotenv import load_dotenv

from .prompts import (
    AGENTS,
    FINAL_REPORT_TEMPLATE,
    ROUND1_TEMPLATE,
    ROUND2_TEMPLATE,
)

load_dotenv()

API_URL = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
MAX_TOKENS = int(os.getenv("CLAUDE_MAX_TOKENS", "4096"))
TIMEOUT = int(os.getenv("CLAUDE_TIMEOUT", "180"))

REVIEWER_KEYS = ["product", "architect", "tester"]
MODERATOR_KEY = "moderator"


def call_claude(system_prompt: str, user_prompt: str) -> str:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("未配置 ANTHROPIC_API_KEY，请在 .env 中填写后重试")

    response = requests.post(
        f"{API_URL}/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": MODEL,
            "max_tokens": MAX_TOKENS,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        },
        timeout=TIMEOUT,
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"Claude API 调用失败（{response.status_code}）：{response.text[:500]}"
        )

    data = response.json()
    text = "".join(
        block.get("text", "")
        for block in data.get("content", [])
        if block.get("type") == "text"
    )
    return text.strip()


def _opinion(agent_key: str, round_no: int, content: str) -> dict:
    return {
        "agent": agent_key,
        "agent_name": AGENTS[agent_key]["name"],
        "round": round_no,
        "content": content,
    }


def run_round1(document: str) -> list[dict]:
    prompt = ROUND1_TEMPLATE.format(document=document)
    results = []
    for key in REVIEWER_KEYS:
        content = call_claude(AGENTS[key]["system"], prompt)
        results.append(_opinion(key, 1, content))
    return results


def run_round2(document: str, round1_results: list[dict]) -> list[dict]:
    opinions = "\n\n".join(
        f"【{item['agent_name']}】\n{item['content']}" for item in round1_results
    )
    prompt = ROUND2_TEMPLATE.format(document=document, opinions=opinions)
    results = []
    for key in REVIEWER_KEYS:
        content = call_claude(AGENTS[key]["system"], prompt)
        results.append(_opinion(key, 2, content))
    return results


def build_report(document: str, messages: list[dict]) -> str:
    discussion = "\n\n".join(
        f"【第 {item['round']} 轮 · {item['agent_name']}】\n{item['content']}"
        for item in messages
    )
    prompt = FINAL_REPORT_TEMPLATE.format(
        document=document, discussion=discussion
    )
    return call_claude(AGENTS[MODERATOR_KEY]["system"], prompt)


def run_review(document: str, rounds: int = 2) -> dict:
    """执行评审流程，返回各轮意见与最终报告（不写数据库）。"""
    messages = run_round1(document)
    if rounds >= 2:
        messages.extend(run_round2(document, messages))
    report = build_report(document, messages)
    return {"messages": messages, "report": report}
