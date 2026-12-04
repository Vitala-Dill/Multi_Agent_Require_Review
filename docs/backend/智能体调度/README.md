# 智能体调度与评审流程

## 职责

`src/agent/agent_service.py` 负责一次评审会的完整编排：

1. 4 位评审按固定顺序依次陈述（`round1`）；
2. `rounds=2` 时进行一轮交叉辩论（`round2`）；
3. 评审主席读取需求文档与全部发言，汇总问题、模拟 4 位专家投票并输出报告（`report`）；
4. 程序校验主席输出、计算结论并追加“评审最终结论”；
5. 返回 `{messages, votes, report, verdict}`，不写数据库。

## 角色与顺序

```python
REVIEWER_KEYS = ["product", "architect", "tester", "ux"]
MODERATOR_KEY = "moderator"
```

四位评审严格串行调用：后一位必须看到同一轮更早发言；并行会破坏上下文依赖，因此本期不采用。

## 模型调用

### `call_claude(system_prompt, user_prompt)`

- 使用 `requests` 直接 POST `{ANTHROPIC_BASE_URL}/v1/messages`，兼容 Anthropic 协议；
- 请求头同时发送 `x-api-key` 与 `Authorization: Bearer`；
- 请求体包含 `model`、`max_tokens`、`system`、`messages`；`MODEL_THINKING=disabled` 时发送 `thinking: {"type": "disabled"}`；
- 缺少 `ANTHROPIC_API_KEY` 时立即抛 `RuntimeError`；
- 网络异常原样抛出；HTTP 非 200 抛固定中文 `RuntimeError`，不回传上游响应体；
- 返回响应中所有 `text` 块拼接后的去空白文本。

### `call_agent(agent_key, stage, user_prompt)`

- 从 `AGENTS[agent_key]["system"]` 取系统提示；未知角色抛 `KeyError`；
- `stage` 仅用于测试替身定位（`round1` / `round2` / `report` / `report_retry`），不参与模型请求；
- 通过 `contextvars` 记录当前角色与阶段，供日志使用。

### 调用预算与可观测性

`run_review()` 通过 `call_budget()` 建立单次评审预算：

- `MAX_MODEL_CALLS`（默认 10）：模型调用次数硬上限；
- `REVIEW_TIMEOUT`（默认 900 秒）：单次评审总时长硬上限；
- 每次调用超时取 `min(CLAUDE_TIMEOUT, 剩余总时长)`；
- 超出预算抛 `RuntimeError` / `ReviewTimeout`，由接口层转为 502 并清理。

日志均为单行 JSON：

- `event=model_call`：角色、阶段、模型、thinking、HTTP 状态、输入/输出 token、耗时、调用序号与上限；
- `event=review_timeout` / `event=budget_exceeded`：预算终止；
- `event=report_retry`：主席输出校验失败重试；
- `event=review_summary`：调用次数、token 汇总与总耗时。

## 轮次运行器

### `run_round1(document, on_message=None)`

按 `REVIEWER_KEYS` 顺序串行调用，提示模板使用 `{document}` 与此前发言 `{history}`；返回 4 条 `round=1` 消息。

### `run_round2(document, previous_messages, on_message=None)`

在 `previous_messages` 基础上继续追加本轮发言；每位评审看到第一轮全部发言与本轮更早发言；返回 4 条 `round=2` 消息。

消息契约：

```python
{"round": 1, "agent": "product", "agent_name": "产品经理", "content": "..."}
```

`on_message` 用于逐条回调（旧流程的渐进持久化），异常时由上层清理。

## 主席报告

`generate_report(document, messages)`：

1. 渲染 `FINAL_REPORT_TEMPLATE`，调用主席，阶段 `report`；
2. `split_moderator_output` 按唯一标记 `<!--VOTES_JSON-->` 切分报告与 JSON；
3. `validate_report_sections` 校验四段顺序；
4. `validate_votes` 校验 4 张票；
5. 任一校验失败时追加修正提示并用 `report_retry` 重试 1 次，仍失败抛 `RuntimeError`；
6. 网络错误、缺少 API Key 不进入重试；
7. `compute_verdict` 计算结论，`append_conclusion` 追加第五段；
8. 返回 `{report, votes, verdict}`，报告中已移除 JSON 块。

## 总流程

`run_review(document, rounds=2, on_message=None)`：

- `rounds` 只允许 1 或 2，否则抛 `ValueError`；
- `rounds=1`：4 次评审 + 1 次主席 = 5 次调用；
- `rounds=2`：8 次评审 + 1 次主席 = 9 次调用；
- 报告校验失败最多 +1 次；
- 不写数据库；任何异常向上抛出。

`run_review_session(session_id, rounds=2)` 保留为旧流程辅助函数：读取文档、逐条写消息、最后写票数与报告。接口层当前使用 `run_review()` + `save_review_result()` 一次性持久化。

## 调用规模

| 场景 | 调用次数 |
| --- | --- |
| `rounds=1` | 5 |
| `rounds=2` | 9 |
| 报告校验失败重试 | +1（上限 1 次） |
| `MAX_MODEL_CALLS` 默认上限 | 10 |

## 测试

- `tests/backend/test_orchestration_rounds.py`：调用封装、历史上下文、轮次顺序；
- `tests/backend/test_orchestration_report.py`：报告切分、四段校验与结论追加；
- `tests/backend/test_orchestration_flow.py`：重试、调用计数、总流程与旧流程；
- `tests/backend/test_model_calls.py`：请求头、thinking、token 日志与预算；
- `tests/backend/test_voting.py`：结论规则与纯函数约束。

## 相关文档

- 需求：[PRD §4 智能体与评审会设计](../../PROJECT_PRD_V1.md)
- [提示词模板](../提示词模板/README.md)
- [计票规则](../计票规则/README.md)
- 实施计划：[智能体调度与评审流程-plan.md](../../design/plans/智能体调度与评审流程-plan.md)
