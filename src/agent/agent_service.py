"""Agent 调度、Claude API 调用与辩论流程。"""

import contextvars
import json
import logging
import os
import re
import time
from contextlib import contextmanager

import requests
from dotenv import load_dotenv

from src.database import finish_session, get_document, save_message, save_votes

from .prompts import (
    AGENTS,
    FINAL_REPORT_TEMPLATE,
    ROUND1_TEMPLATE,
    ROUND2_TEMPLATE,
)

load_dotenv()

logger = logging.getLogger(__name__)

API_URL = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")
MAX_TOKENS = int(os.getenv("CLAUDE_MAX_TOKENS", "4096"))
TIMEOUT = int(os.getenv("CLAUDE_TIMEOUT", "180"))

REVIEWER_KEYS = ["product", "architect", "tester", "ux"]
MODERATOR_KEY = "moderator"
MAX_DEBATE_ROUNDS = 2
VOTE_OPTIONS = ("通过", "有条件通过", "不通过")
REASON_LABELS = frozenset(VOTE_OPTIONS)
VOTES_MARKER = "<!--VOTES_JSON-->"
REPORT_SECTIONS = ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")

DEFAULT_MAX_MODEL_CALLS = 10
DEFAULT_REVIEW_TIMEOUT = 900
REPORT_RETRY_LIMIT = 1
_NUMBERING_PREFIX = re.compile(r"^[一二三四五六七八九十]+、\s*")

_MODEL_BUDGET: contextvars.ContextVar["CallBudget | None"] = contextvars.ContextVar(
    "model_call_budget", default=None
)
_CALL_CONTEXT: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "model_call_context", default=None
)
_TOKEN_SINK: contextvars.ContextVar["TokenSink | None"] = contextvars.ContextVar(
    "model_token_sink", default=None
)


class TokenSink:
    """流式评审的 token 回调；未启用流式时不会写入上下文。"""

    def __init__(self, on_start=None, on_token=None):
        self.on_start = on_start
        self.on_token = on_token

    def start(self, agent_key: str, stage: str) -> None:
        if self.on_start:
            self.on_start(agent_key, stage)

    def token(self, agent_key: str, stage: str, text: str) -> None:
        if self.on_token and text:
            self.on_token(agent_key, stage, text)


class ReviewTimeout(RuntimeError):
    """单次评审总时长超限。"""


class CallBudget:
    """单次评审的模型调用上限、总时长上限与 token 累计。"""

    def __init__(self, limit: int, timeout: int | None = None):
        self.limit = limit
        self.timeout = timeout if timeout is not None else review_timeout()
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.started = time.perf_counter()
        self.deadline = self.started + self.timeout

    def remaining(self) -> float:
        return self.deadline - time.perf_counter()

    def consume(self) -> None:
        if self.remaining() <= 0:
            raise ReviewTimeout(
                f"本次评审超过总时长上限 {self.timeout} 秒，已终止"
            )
        if self.calls >= self.limit:
            raise RuntimeError(
                f"本次评审模型调用次数超过上限 {self.limit}，已终止"
            )
        self.calls += 1

    def add_usage(self, input_tokens, output_tokens) -> None:
        if isinstance(input_tokens, int):
            self.input_tokens += input_tokens
        if isinstance(output_tokens, int):
            self.output_tokens += output_tokens


def max_model_calls() -> int:
    """读取单次评审调用上限；非法配置或非正数回退默认值。"""
    raw = os.getenv("MAX_MODEL_CALLS")
    try:
        value = int(raw) if raw is not None else DEFAULT_MAX_MODEL_CALLS
    except (TypeError, ValueError):
        return DEFAULT_MAX_MODEL_CALLS
    return value if value > 0 else DEFAULT_MAX_MODEL_CALLS


def review_timeout() -> int:
    """读取单次评审总时长上限；非法配置或非正数回退默认值。"""
    raw = os.getenv("REVIEW_TIMEOUT")
    try:
        value = int(raw) if raw is not None else DEFAULT_REVIEW_TIMEOUT
    except (TypeError, ValueError):
        return DEFAULT_REVIEW_TIMEOUT
    return value if value > 0 else DEFAULT_REVIEW_TIMEOUT


def model_thinking() -> str:
    """DeepSeek 默认关闭 thinking，避免推理 token 挤占报告输出预算。"""
    return os.getenv("MODEL_THINKING", "disabled").strip().lower()


@contextmanager
def call_budget(limit: int | None = None, timeout: int | None = None):
    """在当前上下文内启用调用预算，退出时恢复上一层上下文。"""
    budget = CallBudget(
        limit if limit is not None else max_model_calls(),
        timeout,
    )
    token = _MODEL_BUDGET.set(budget)
    try:
        yield budget
    finally:
        _MODEL_BUDGET.reset(token)


@contextmanager
def token_stream(on_start=None, on_token=None):
    """在当前上下文内启用 token 回调；两个回调都为空时保持非流式调用。"""
    sink = TokenSink(on_start, on_token) if (on_start or on_token) else None
    token = _TOKEN_SINK.set(sink)
    try:
        yield sink
    finally:
        _TOKEN_SINK.reset(token)


def _log_call(
    context: dict,
    *,
    status: str,
    started: float,
    http_status=None,
    input_tokens=None,
    output_tokens=None,
    budget: "CallBudget | None" = None,
    error: str | None = None,
) -> None:
    record = {
        "event": "model_call",
        "agent": context.get("agent"),
        "stage": context.get("stage"),
        "model": MODEL,
        "thinking": model_thinking(),
        "status": status,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        "http_status": http_status,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "call_index": budget.calls if budget else None,
        "call_limit": budget.limit if budget else None,
        "review_timeout_s": budget.timeout if budget else None,
    }
    if error:
        record["error"] = error
    logger.info(json.dumps(record, ensure_ascii=False))


def _prepare_call(system_prompt: str, user_prompt: str):
    """校验 API Key、消费调用预算并组装请求参数。"""
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("未配置 ANTHROPIC_API_KEY，请在 .env 中填写后重试")

    context = _CALL_CONTEXT.get() or {}
    budget = _MODEL_BUDGET.get()
    if budget is not None:
        try:
            budget.consume()
        except ReviewTimeout:
            logger.warning(
                json.dumps(
                    {
                        "event": "review_timeout",
                        "agent": context.get("agent"),
                        "stage": context.get("stage"),
                        "review_timeout_s": budget.timeout,
                    },
                    ensure_ascii=False,
                )
            )
            raise
        except RuntimeError:
            logger.warning(
                json.dumps(
                    {
                        "event": "budget_exceeded",
                        "agent": context.get("agent"),
                        "stage": context.get("stage"),
                        "call_limit": budget.limit,
                    },
                    ensure_ascii=False,
                )
            )
            raise

    started = time.perf_counter()
    remaining = budget.remaining() if budget is not None else TIMEOUT
    request_timeout = min(TIMEOUT, max(0.1, remaining))
    payload = {
        "model": MODEL,
        "max_tokens": MAX_TOKENS,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
    }
    if model_thinking() == "disabled":
        payload["thinking"] = {"type": "disabled"}
    headers = {
        "x-api-key": api_key,
        "Authorization": f"Bearer {api_key}",
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    return api_key, context, budget, started, request_timeout, payload, headers


def call_claude(system_prompt: str, user_prompt: str) -> str:
    _, context, budget, started, request_timeout, payload, headers = _prepare_call(
        system_prompt, user_prompt
    )
    try:
        response = requests.post(
            f"{API_URL}/v1/messages",
            headers=headers,
            json=payload,
            timeout=request_timeout,
        )
    except requests.RequestException as exc:
        _log_call(
            context,
            status="network_error",
            started=started,
            budget=budget,
            error=type(exc).__name__,
        )
        raise

    if response.status_code != 200:
        _log_call(
            context,
            status="http_error",
            started=started,
            http_status=response.status_code,
            budget=budget,
        )
        raise RuntimeError(
            f"模型 API 调用失败（HTTP {response.status_code}），请检查模型配置后重试"
        )

    data = response.json()
    usage = data.get("usage") or {}
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    if budget is not None:
        budget.add_usage(input_tokens, output_tokens)
    _log_call(
        context,
        status="ok",
        started=started,
        http_status=response.status_code,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        budget=budget,
    )

    text = "".join(
        block.get("text", "")
        for block in data.get("content", [])
        if block.get("type") == "text"
    )
    return text.strip()


def call_claude_stream(system_prompt: str, user_prompt: str, on_token=None) -> str:
    """以 SSE 方式调用模型，逐段回调 on_token；不支持流式时回退为普通 JSON。"""
    _, context, budget, started, request_timeout, payload, headers = _prepare_call(
        system_prompt, user_prompt
    )
    try:
        response = requests.post(
            f"{API_URL}/v1/messages",
            headers=headers,
            json=payload,
            timeout=request_timeout,
            stream=True,
        )
    except requests.RequestException as exc:
        _log_call(
            context,
            status="network_error",
            started=started,
            budget=budget,
            error=type(exc).__name__,
        )
        raise

    if response.status_code != 200:
        response.close()
        _log_call(
            context,
            status="http_error",
            started=started,
            http_status=response.status_code,
            budget=budget,
        )
        raise RuntimeError(
            f"模型 API 调用失败（HTTP {response.status_code}），请检查模型配置后重试"
        )

    content_type = (getattr(response, "headers", None) or {}).get(
        "content-type", ""
    ).lower()
    chunks: list[str] = []
    input_tokens = None
    output_tokens = None

    try:
        if "text/event-stream" not in content_type:
            # 兼容不支持 SSE 的端点：整包读取后一次性回调。
            data = response.json()
            usage = data.get("usage") or {}
            input_tokens = usage.get("input_tokens")
            output_tokens = usage.get("output_tokens")
            text = "".join(
                block.get("text", "")
                for block in data.get("content", [])
                if block.get("type") == "text"
            )
            if text:
                chunks.append(text)
                if on_token:
                    on_token(text)
        else:
            for raw_line in response.iter_lines(decode_unicode=True):
                if budget is not None and budget.remaining() <= 0:
                    logger.warning(
                        json.dumps(
                            {
                                "event": "review_timeout",
                                "agent": context.get("agent"),
                                "stage": context.get("stage"),
                                "review_timeout_s": budget.timeout,
                            },
                            ensure_ascii=False,
                        )
                    )
                    raise ReviewTimeout(
                        f"本次评审超过总时长上限 {budget.timeout} 秒，已终止"
                    )
                if raw_line is None:
                    continue
                if isinstance(raw_line, bytes):
                    raw_line = raw_line.decode("utf-8", "replace")
                line = raw_line.strip()
                if not line.startswith("data:"):
                    continue
                data_text = line[5:].strip()
                if not data_text or data_text == "[DONE]":
                    continue
                try:
                    event = json.loads(data_text)
                except json.JSONDecodeError:
                    continue

                event_type = event.get("type")
                if event_type == "content_block_delta":
                    delta = event.get("delta") or {}
                    if delta.get("type") == "text_delta":
                        text = delta.get("text") or ""
                        if text:
                            chunks.append(text)
                            if on_token:
                                on_token(text)
                elif event_type == "message_start":
                    usage = (event.get("message") or {}).get("usage") or {}
                    input_tokens = usage.get("input_tokens", input_tokens)
                elif event_type == "message_delta":
                    usage = event.get("usage") or {}
                    output_tokens = usage.get("output_tokens", output_tokens)
                elif event_type == "error":
                    _log_call(
                        context,
                        status="stream_error",
                        started=started,
                        budget=budget,
                    )
                    raise RuntimeError("模型 API 调用失败，请检查模型配置后重试")
    except requests.RequestException as exc:
        _log_call(
            context,
            status="network_error",
            started=started,
            budget=budget,
            error=type(exc).__name__,
        )
        raise
    finally:
        response.close()

    if budget is not None:
        budget.add_usage(input_tokens, output_tokens)
    _log_call(
        context,
        status="ok",
        started=started,
        http_status=response.status_code,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        budget=budget,
    )
    return "".join(chunks).strip()


def call_agent(agent_key: str, stage: str, user_prompt: str) -> str:
    """按角色取 System Prompt 调用模型，返回去空白文本。

    stage 仅用于测试替身定位调用阶段，不参与模型请求；网络异常原样向上抛出。
    """
    # AGENTS[agent_key] 在角色未知时直接抛 KeyError，不吞成其他异常。
    system_prompt = AGENTS[agent_key]["system"]
    token = _CALL_CONTEXT.set({"agent": agent_key, "stage": stage})
    try:
        sink = _TOKEN_SINK.get()
        if sink is not None:
            sink.start(agent_key, stage)
            return call_claude_stream(
                system_prompt,
                user_prompt,
                on_token=lambda text: sink.token(agent_key, stage, text),
            ).strip()
        return call_claude(system_prompt, user_prompt).strip()
    finally:
        _CALL_CONTEXT.reset(token)


def _opinion(agent_key: str, round_no: int, content: str) -> dict:
    return {
        "agent": agent_key,
        "agent_name": AGENTS[agent_key]["name"],
        "round": round_no,
        "content": content,
    }


def format_history(messages: list[dict]) -> str:
    """把历史发言格式化为带轮次与角色名的上下文。"""
    if not messages:
        return "（暂无历史发言，你是本轮第一位发言的评审角色。）"
    return "\n\n".join(
        f"【第 {item['round']} 轮 · {item['agent_name']}】\n{item['content']}"
        for item in messages
    )


def run_round1(document: str, on_message=None) -> list[dict]:
    """第一轮：4 位评审按固定顺序依次发言，每次携带此前全部发言。"""
    messages: list[dict] = []
    for key in REVIEWER_KEYS:
        prompt = ROUND1_TEMPLATE.format(
            document=document, history=format_history(messages)
        )
        # 串行调用：后一位评审必须看到同一轮更早的全部发言。
        content = call_agent(key, "round1", prompt)
        item = _opinion(key, 1, content)
        messages.append(item)
        if on_message:
            on_message(item)
    return messages


def run_round2(
    document: str, previous_messages: list[dict], on_message=None
) -> list[dict]:
    """第二轮辩论：每位评审可看到第一轮全部发言与本轮更早的发言。"""
    history = list(previous_messages)
    new_messages: list[dict] = []
    for key in REVIEWER_KEYS:
        prompt = ROUND2_TEMPLATE.format(
            document=document, opinions=format_history(history)
        )
        # history 同时包含第一轮全部与本轮更早发言，调用后追加当前发言。
        content = call_agent(key, "round2", prompt)
        item = _opinion(key, 2, content)
        history.append(item)
        new_messages.append(item)
        if on_message:
            on_message(item)
    return new_messages


def _strip_code_fence(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:]).strip() if len(lines) > 1 else ""
    if text.endswith("```"):
        text = text[:-3].strip()
    return text


def validate_votes(payload: dict) -> list[dict]:
    """校验主席输出的 4 张模拟票，按固定角色顺序返回规范化列表。

    纯函数：不读写数据库、不调用模型、不读取环境变量，也不修改入参。
    角色顺序必须与 REVIEWER_KEYS 一致，不做静默排序。
    """
    if not isinstance(payload, dict):
        raise RuntimeError("投票 JSON 不是有效的对象")

    votes = payload.get("votes")
    if not isinstance(votes, list):
        raise RuntimeError("投票 JSON 缺少 votes 列表")
    if len(votes) != len(REVIEWER_KEYS):
        raise RuntimeError("评审主席必须为 4 位专家各输出一张票")

    normalized: list[dict] = []
    seen: set[str] = set()
    for item in votes:
        if not isinstance(item, dict):
            raise RuntimeError("投票条目格式不合法")

        agent = item.get("agent")
        if agent not in REVIEWER_KEYS:
            raise RuntimeError(f"投票包含未知角色：{agent}")
        if agent in seen:
            raise RuntimeError(f"角色 {agent} 重复投票")
        seen.add(agent)

        vote = item.get("vote")
        if isinstance(vote, str):
            vote = vote.strip()
        if vote not in VOTE_OPTIONS:
            raise RuntimeError(f"角色 {agent} 的投票值不合法：{item.get('vote')}")

        reason = item.get("reason")
        reason = reason.strip() if isinstance(reason, str) else ""
        if not reason:
            raise RuntimeError(f"角色 {agent} 的投票理由为空")
        if reason in REASON_LABELS:
            raise RuntimeError(f"角色 {agent} 的投票理由过于简略")

        normalized.append(
            {
                "agent": agent,
                "agent_name": AGENTS[agent]["name"],
                "vote": vote,
                "reason": reason,
            }
        )

    if [item["agent"] for item in normalized] != REVIEWER_KEYS:
        raise RuntimeError(
            "投票角色顺序必须为 product、architect、tester、ux"
        )
    return normalized


def split_moderator_output(text: str) -> tuple[str, dict]:
    """按唯一标记切分主席输出，返回报告文本与投票字典。

    JSON 只做语法与类型校验，投票字段由 validate_votes 负责。
    """
    marker_count = text.count(VOTES_MARKER)
    if marker_count == 0:
        raise RuntimeError("主席输出缺少投票 JSON 标记")
    if marker_count > 1:
        raise RuntimeError("主席输出包含重复的投票 JSON 标记")

    report_part, raw = text.split(VOTES_MARKER)
    report = report_part.strip()
    # 先去掉可选的 json 代码围栏，再按标准 JSON 解析。
    raw = _strip_code_fence(raw)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"评审主席输出的投票 JSON 无法解析：{exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("投票 JSON 不是有效的对象")
    return report, payload


def validate_report_sections(report: str) -> None:
    """校验四段标题按固定顺序出现；缺失或错序抛 RuntimeError。

    同时接受 "## 评审概述" 与 "## 一、评审概述" 两种标题写法。
    """
    headings: list[str] = []
    for line in report.splitlines():
        title = line.strip()
        if title.startswith("#"):
            title = title.lstrip("#").strip()
        title = _NUMBERING_PREFIX.sub("", title)
        if title in REPORT_SECTIONS and title not in headings:
            headings.append(title)

    missing = [section for section in REPORT_SECTIONS if section not in headings]
    if missing:
        raise RuntimeError(f"评审报告缺少章节：{'、'.join(missing)}")
    if headings != list(REPORT_SECTIONS):
        raise RuntimeError("评审报告章节顺序不正确")


def build_report_prompt(document: str, messages: list[dict]) -> str:
    """渲染主席提示词，辩论记录使用全部消息。"""
    return FINAL_REPORT_TEMPLATE.format(
        document=document, discussion=format_history(messages)
    )


def parse_moderator_output(text: str) -> tuple[str, list[dict]]:
    """从主席输出中拆出 Markdown 报告与 4 张模拟票。"""
    report, payload = split_moderator_output(text)
    if not report:
        raise RuntimeError("评审主席报告为空")
    return report, validate_votes(payload)


def compute_verdict(votes: list[dict]) -> str:
    """按固定规则由程序计算结论，只读取 vote 字段，模型不得改写。"""
    if not isinstance(votes, list) or len(votes) != len(REVIEWER_KEYS):
        raise RuntimeError("结论计算需要恰好 4 张投票")

    values: list[str] = []
    for item in votes:
        if not isinstance(item, dict):
            raise RuntimeError("投票条目格式不合法")
        vote = item.get("vote")
        if isinstance(vote, str):
            vote = vote.strip()
        if vote not in VOTE_OPTIONS:
            raise RuntimeError(f"投票值不合法：{item.get('vote')}")
        values.append(vote)

    if values.count("不通过") >= 2:
        return "不通过"
    if "有条件通过" in values:
        return "有条件通过"
    return "通过"


def append_conclusion(report: str, votes: list[dict], verdict: str) -> str:
    """在报告末尾追加由程序计算的“评审最终结论”。"""
    # 去掉模型可能自行输出的“最终结论：”行，结论只能由程序写入。
    lines = [
        line
        for line in report.splitlines()
        if not line.strip().startswith("最终结论：")
    ]
    body = "\n".join(lines).rstrip()
    counts = {
        option: sum(1 for item in votes if item["vote"] == option)
        for option in VOTE_OPTIONS
    }
    tally = (
        f"通过 {counts['通过']} 票，有条件通过 {counts['有条件通过']} 票，"
        f"不通过 {counts['不通过']} 票。"
    )
    basis = (
        "不通过票数达到 2 票即判为“不通过”；否则存在“有条件通过”票判为"
        "“有条件通过”；否则判为“通过”。"
    )
    return (
        f"{body}\n\n## 评审最终结论\n\n"
        f"最终结论：{verdict}\n\n"
        f"- 计票结果：{tally}\n"
        f"- 程序计算依据：{basis}\n"
        "- 待确认事项：请需求方逐项确认上述问题与风险，明确责任人和完成时间。\n"
        "- 下一步行动：修订需求后重新提交评审；高优先级风险未闭环前不得进入开发。"
    )


def _parse_report_output(raw: str) -> tuple[str, list[dict]]:
    """切分并校验主席输出；校验失败统一抛 RuntimeError。"""
    report, payload = split_moderator_output(raw)
    if not report:
        raise RuntimeError("评审主席报告为空")
    validate_report_sections(report)
    return report, validate_votes(payload)


def generate_report(document: str, messages: list[dict]) -> dict:
    """调用主席生成报告与投票；仅对输出校验失败重试，次数有上限。"""
    prompt = build_report_prompt(document, messages)
    # 模型调用位于 try 之外：网络异常与缺少 API Key 不触发重试。
    raw = call_agent(MODERATOR_KEY, "report", prompt)
    for attempt in range(REPORT_RETRY_LIMIT + 1):
        try:
            report, votes = _parse_report_output(raw)
            break
        except RuntimeError as exc:
            if attempt >= REPORT_RETRY_LIMIT:
                raise
            logger.warning(
                json.dumps(
                    {
                        "event": "report_retry",
                        "attempt": attempt + 1,
                        "error": str(exc),
                    },
                    ensure_ascii=False,
                )
            )
            retry_prompt = (
                f"{prompt}\n\n上一次输出不合法：{exc}。"
                "请严格按系统提示重新输出：先写包含评审概述、主要风险清单、"
                "优化建议清单、投票汇总四段的 Markdown 报告，再输出 "
                f"{VOTES_MARKER} 和恰好 4 张票的 JSON。"
            )
            raw = call_agent(MODERATOR_KEY, "report_retry", retry_prompt)

    verdict = compute_verdict(votes)
    return {
        "report": append_conclusion(report, votes, verdict),
        "votes": votes,
        "verdict": verdict,
    }


def run_review(
    document: str,
    rounds: int = 2,
    on_message=None,
    on_start=None,
    on_token=None,
) -> dict:
    """执行评审流程，返回消息、投票、报告与结论（不写数据库）。

    on_start / on_token 仅在流式端点使用；不传时保持原有非流式调用。
    """
    if rounds not in (1, MAX_DEBATE_ROUNDS):
        raise ValueError("辩论轮数只能是 1 或 2")

    with call_budget() as budget:
        try:
            with token_stream(on_start, on_token):
                messages = run_round1(document, on_message=on_message)
                if rounds >= 2:
                    messages.extend(
                        run_round2(document, messages, on_message=on_message)
                    )

                result = generate_report(document, messages)
        finally:
            logger.info(
                json.dumps(
                    {
                        "event": "review_summary",
                        "rounds": rounds,
                        "calls": budget.calls,
                        "call_limit": budget.limit,
                        "timeout_s": budget.timeout,
                        "input_tokens": budget.input_tokens,
                        "output_tokens": budget.output_tokens,
                        "elapsed_ms": round(
                            (time.perf_counter() - budget.started) * 1000, 1
                        ),
                    },
                    ensure_ascii=False,
                )
            )

    return {
        "messages": messages,
        "votes": result["votes"],
        "report": result["report"],
        "verdict": result["verdict"],
    }


def run_review_session(session_id: str, rounds: int = 2) -> dict:
    """读取会话文档并完成评审，逐条写入消息，最后写入投票与报告。"""
    document = get_document(session_id)
    if not document:
        raise RuntimeError("会话缺少需求文档")

    def persist_message(item: dict) -> None:
        save_message(
            session_id,
            item["round"],
            item["agent"],
            item["agent_name"],
            item["content"],
        )

    result = run_review(document["content"], rounds=rounds, on_message=persist_message)
    save_votes(session_id, result["votes"])
    finish_session(session_id, result["report"], result["verdict"])
    return result
