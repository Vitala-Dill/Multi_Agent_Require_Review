# 智能体调度与评审流程 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码。

**目标**：在现有 `agent/agent_service.py` 上实现 PRD V1.1 的评审会流程：4 位评审按固定顺序依次陈述、`rounds=2` 时进行一轮交叉辩论；主席通过一次调用汇总问题、模拟 4 位专家投票并输出四段式报告与投票 JSON；程序解析 JSON、计算结论、追加“评审最终结论”并返回 `{messages, votes, report, verdict}`。`run_review` 不写数据库；`run_review_session` 负责逐条写入消息，并在结束时写入投票、报告与结论。

**架构**：调度层负责编排、校验与持久化入口。每次模型调用都经过 `call_agent(agent_key, stage, user_prompt)`（测试替身注入点）。4 位评审按 `REVIEWER_KEYS` 固定顺序**串行**调用，每位评审的 Prompt 携带此前全部发言；这是上下文依赖，不能并行。主席输出用 `<!--VOTES_JSON-->` 分隔报告与 JSON；程序校验 4 张票、agent 集合、投票枚举与理由，失败按“同一阶段重试 1 次”处理；仍失败抛 `RuntimeError`，由接口层转为 502 并标记会话失败。报告四段结构校验尚未实现，列为后续补齐项。

**技术栈**：Python 3.10+、`requests`（沿用现有 `call_claude`）、标准库 `json`。

**需求基线**：`docs/PROJECT_PRD_V1.md` §4.2（流程）、§4.3（阶段与投票）、§4.4（报告结构）、§4.5（Prompt 约束）、§4.6（调用规模）、§6.2（可靠性）、AC-03 至 AC-19。

**前置计划**：测试基础设施、提示词模板、投票规则与结论校验、报告与导出。
**后续计划**：接口层、文档与配置同步。

## 全局约束

- 语言：错误信息、注释中文。
- 角色 key：`product`、`architect`、`tester`、`ux`；主席 `moderator`；发言顺序固定为 `product` → `architect` → `tester` → `ux`。
- 阶段名固定：`round1`、`round2`、`report`、`report_retry`（供测试替身定位）。
- 轮数：`rounds` 仅允许 1 或 2；1 = 仅依次陈述，2 = 依次陈述 + 一轮交叉辩论。
- 投票枚举：`通过` / `有条件通过` / `不通过`；结论字符串相同。
- 投票规则：4 张票；不通过 ≥ 2 → 不通过；否则有条件通过 ≥ 1 → 有条件通过；否则通过。
- 调用规模：`rounds=1` 为 5 次；`rounds=2` 为 9 次；报告校验失败最多重试 1 次；网络错误不重试。
- 数据：`run_review` 不写数据库；`run_review_session` 通过 `database` 写入消息、票与报告；模型调用期间不持有数据库连接。
- 安全：上传文档只作为评审对象；不把 `ANTHROPIC_API_KEY` 写入 Prompt 或返回值。
- 测试：模型调用全部由 `fake_agent` 替身提供；不得发起真实网络请求。
- 文档变更：先自审并向用户呈现复核结论，用户批准后才可 commit / push。

## 复核重点

1. **重试次数失控**：报告校验失败只能重试 1 次，网络错误不得触发重试；由任务 5、6 的调用计数用例覆盖。
2. **JSON 与报告未分离**：必须按 `<!--VOTES_JSON-->` 切分；标记缺失、JSON 非法、报告缺段均视为失败；由任务 3 的用例覆盖。
3. **票数与角色顺序**：必须恰好 4 张票，agent 顺序固定；重复、缺失、额外角色均失败；由任务 4 的用例覆盖。
4. **结论不可由模型改写**：结论只由 `compute_verdict` 计算，报告中的 JSON 与表格不参与结论；由任务 4、5 的用例覆盖。
5. **上下文顺序**：4 位评审必须按固定顺序串行调用，后一位必须看到此前全部发言；由任务 2 的历史上下文用例覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `agent/agent_service.py`（修改） | 调用封装、轮次、主席报告解析、校验、结论、总编排 |
| `tests/test_orchestration_rounds.py`（新建） | 轮次、顺序与历史上下文 |
| `tests/test_orchestration_report.py`（新建） | 报告切分、JSON 校验、结论追加 |
| `tests/test_orchestration_flow.py`（新建） | 重试、完整流程与调用计数 |

## 任务 1：调用封装、角色常量与意见格式化

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_rounds.py`

**接口**
- 消费：`agent.prompts.AGENTS`、现有 `call_claude(system_prompt, user_prompt)`。
- 产出：
  - `REVIEWER_KEYS = ["product", "architect", "tester", "ux"]`；`MODERATOR_KEY = "moderator"`。
  - `call_agent(agent_key: str, stage: str, user_prompt: str) -> str`：取 `AGENTS[agent_key]["system"]` 作为系统提示，调用 `call_claude`，返回去空白文本；未知角色抛 `KeyError`。
  - `RuntimeError`：所有“输出无法解析 / 校验不通过”的失败类型（接口层统一转为 502）。
  - `format_history(messages: list[dict]) -> str`：按消息顺序输出 `【第 N 轮 · 角色名】` 加正文，段落之间空行分隔；空列表返回“你是本轮第一位发言的评审角色”说明。
- 约束：`call_claude` 的 HTTP 细节保持不变；不得在 `call_agent` 中捕获网络异常。

- [ ] **步骤 1：编写失败测试**：
  - `test_call_agent_uses_role_system_prompt`：monkeypatch `call_claude`，断言系统提示等于 `AGENTS["ux"]["system"]`、用户提示原样传入、返回值去首尾空白。
  - `test_call_agent_unknown_role_raises_key_error`：`agent_key="ceo"` 抛 `KeyError`。
  - `test_format_history_order_and_headers`：三条消息格式化后断言标题顺序与原文完整。
  - `test_reviewer_keys_are_four_reviewers`：断言常量内容与顺序。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_rounds.py -q`。
- [ ] **步骤 3：实现**：增加常量、`call_agent`、`RuntimeError`、`format_opinions`；保留 `call_claude` 原实现。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_rounds.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 增加模型调用封装与评审角色常量`。

## 任务 2：两轮顺序运行器与历史上下文

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_rounds.py`

**接口**
- 消费：任务 1 的 `call_agent`、`format_history`；`agent.prompts` 的两个轮次模板。
- 产出：
  - `format_history(messages: list[dict]) -> str`：按消息顺序输出 `【第 N 轮 · 角色名】` 加正文；空列表返回“你是本轮第一位发言的评审角色”说明。
  - `run_round1(document: str, on_message=None) -> list[dict]`：按 `REVIEWER_KEYS` 顺序**串行**调用，每位评审的 `{history}` 为同一轮更早发言；第一位为空；阶段 `round1`；返回 4 条消息，`round=1`。
  - `run_round2(document: str, previous_messages: list[dict], on_message=None) -> list[dict]`：按固定顺序串行调用，每位评审的 `{opinions}` 为第一轮全部发言 + 本轮更早发言；阶段 `round2`；返回 4 条消息，`round=2`。
  - 消息字典契约：`round`（整数）、`agent`（key）、`agent_name`（展示名）、`content`（文本）。
- 约束：不得并行；每位评审的提示必须包含此前全部发言；任一调用异常向上抛出；`on_message` 用于逐条持久化，异常时由上层清理。

- [ ] **步骤 1：编写失败测试**：
  - `test_run_round1_produces_four_messages_in_order`：断言 4 条消息的角色顺序、`round=1`、展示名正确。
  - `test_run_round1_prompts_contain_document`：断言四次调用的用户提示都包含文档正文。
  - `test_run_round1_history_grows`：断言第 1 位的历史为空说明，第 2 位包含第 1 位发言，第 4 位包含前 3 位发言。
  - `test_run_round2_includes_round1_and_earlier_this_round`：断言第 1 位的 `{opinions}` 含第一轮全部 4 条；第 4 位还含本轮前 3 条。
  - `test_round_runner_propagates_failure`：某角色排队 `RuntimeError`，断言整轮抛出该异常。
  - `test_on_message_called_per_message`：断言每生成一条消息就回调一次，顺序正确。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_rounds.py -q`。
- [ ] **步骤 3：实现**：串行循环 4 个 `call_agent`；维护历史列表；渲染模板；组装消息；逐条回调。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_rounds.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现两轮顺序评审运行器`。

## 任务 3：主席报告切分与四段校验

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_report.py`

**接口**
- 消费：任务 1 的 `call_agent`、`RuntimeError`；`FINAL_REPORT_TEMPLATE`。
- 产出：
  - 常量 `VOTES_MARKER = "<!--VOTES_JSON-->"`、`REPORT_SECTIONS = ("评审概述", "主要风险清单", "优化建议清单", "投票汇总")`。
  - `split_moderator_output(text: str) -> tuple[str, dict]`：
    - 必须找到且只找到一次 `VOTES_MARKER`，否则抛 `RuntimeError("主席输出缺少投票 JSON 标记")`；
    - 标记前文本为报告，标记后文本为 JSON；去掉首尾空白与可选的 `json` 代码围栏；
    - `json.loads` 后必须是字典，否则抛 `RuntimeError("投票 JSON 不是有效的对象")`；
    - 返回 `(report, payload)`。
  - `validate_report_sections(report: str) -> None`：报告必须依次包含四个二级标题（允许 `## ` 前缀）；缺失或顺序错误抛 `RuntimeError`。
  - `build_report_prompt(document: str, messages: list[dict]) -> str`：用 `FINAL_REPORT_TEMPLATE` 渲染，`{discussion}` 为全部消息。
- 约束：报告正文中不得保留 JSON 标记；JSON 解析失败与报告缺段是两类不同错误信息。

- [ ] **步骤 1：编写失败测试**：
  - `test_split_returns_report_and_payload`：合法输入返回四段报告与字典。
  - `test_split_missing_marker_raises`：无标记抛错，信息含“投票 JSON 标记”。
  - `test_split_duplicate_marker_raises`：两个标记抛错。
  - `test_split_invalid_json_raises`：标记后不是 JSON 抛错。
  - `test_split_strips_json_code_fence`：标记后使用代码围栏时仍能解析。
  - `test_validate_report_sections_accepts_four`：四个标题齐全通过。
  - `test_validate_report_sections_missing_one_raises`：缺“优化建议清单”抛错。
  - `test_validate_report_sections_wrong_order_raises`：顺序错误抛错。
  - `test_build_report_prompt_contains_document_and_messages`：断言渲染结果含文档与全部发言。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_report.py -q`。
- [ ] **步骤 3：实现**：按接口实现切分、校验与提示构造。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_report.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现主席报告切分与四段结构校验`。

## 任务 4：投票校验与结论计算

**文件**
- 修改：`agent/agent_service.py`
- 修改：`agent/agent_service.py`（投票校验与结论函数）
- 测试：`tests/test_orchestration_report.py`

**接口**
- 消费：任务 3 的 `payload`；本模块的 `validate_votes`、`compute_verdict`。
- 产出：
  - `validate_votes(payload: dict) -> list[dict]`：
    - `payload["votes"]` 必须是恰好 4 项的列表；
    - 每项含 `agent`、`vote`、`reason`；`agent` 顺序必须为 `product`、`architect`、`tester`、`ux`；
    - `vote` 只能取 `通过` / `有条件通过` / `不通过`；
    - `reason` 去空白后非空，且不能只写投票标签；
    - 返回规范化列表，每项增加 `agent_name`。
  - `compute_verdict(votes: list[dict]) -> str`：不通过 ≥ 2 → `不通过`；否则有条件通过 ≥ 1 → `有条件通过`；否则 `通过`。
  - `append_conclusion(report: str, votes: list[dict], verdict: str) -> str`：在报告末尾追加固定二级标题“评审最终结论”，包含：
    - `最终结论：<verdict>`；
    - 三种票型数量；
    - 一句程序计算依据；
    - 待确认事项与下一步行动（固定说明）。
- 约束：结论不得读取报告正文或模型文字；只读取 4 张票。

- [ ] **步骤 1：编写失败测试**：
  - `test_validate_votes_accepts_four_in_order`：4 张合法票通过，返回顺序与 agent_name 正确。
  - `test_validate_votes_rejects_wrong_count`：3 张或 5 张抛错。
  - `test_validate_votes_rejects_duplicate_agent`：重复 agent 抛错。
  - `test_validate_votes_rejects_wrong_order`：顺序错误抛错。
  - `test_validate_votes_rejects_invalid_vote`：`弃权` 抛错。
  - `test_validate_votes_rejects_empty_reason`：空白理由抛错。
  - `test_validate_votes_rejects_label_only_reason`：理由仅为“通过”抛错。
  - `test_compute_verdict_covers_all_key_combinations`：4 通过、1 有条件、4 有条件、2 不通过、3 不通过、1 不通过 + 1 有条件 + 2 通过。
  - `test_append_conclusion_contains_verdict_and_counts`：断言结论、三种数量与固定标题出现。
  - `test_append_conclusion_does_not_include_raw_json`：断言输出不含 `VOTES_JSON` 或 `"votes"`。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_report.py -q`。
- [ ] **步骤 3：实现**：在 `agent/agent_service.py` 实现校验与结论纯函数；在调度层实现 `append_conclusion`。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_report.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现投票校验与程序结论追加`。

## 任务 5：主席调用与单次重试

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_flow.py`

**接口**
- 消费：任务 3、4 的切分、校验、结论；`call_agent`。
- 产出：
  - `generate_report(document: str, messages: list[dict]) -> dict`：
    1. 用 `build_report_prompt` 渲染，调用主席，阶段 `report`；
    2. `split_moderator_output` → `validate_report_sections` → `validate_votes`；
    3. 若任一校验抛 `RuntimeError`，用同一模板追加修正提示再调用一次，阶段 `report_retry`；
    4. 第二次仍失败则抛出；
    5. 计算结论，调用 `append_conclusion`，返回 `{report, votes, verdict}`。
  - 网络异常（`requests` 异常或缺少 API Key 的 `RuntimeError`）不进入重试。
- 约束：重试只针对输出校验失败；主席调用最多 2 次；报告返回前必须已移除 JSON 块。

- [ ] **步骤 1：编写失败测试**：
  - `test_generate_report_success_first_try`：替身返回合法四段 + JSON，断言返回三键、4 张票、结论正确、报告不含 JSON 标记。
  - `test_generate_report_retries_after_missing_marker`：第一次无标记、第二次合法，断言调用 2 次且成功。
  - `test_generate_report_retries_after_invalid_votes`：第一次 3 张票、第二次 4 张，断言成功。
  - `test_generate_report_fails_after_two_invalid`：两次非法，断言抛 `RuntimeError`，调用 2 次。
  - `test_generate_report_network_error_not_retried`：替身抛 `requests.Timeout`，断言调用 1 次并原样抛出。
  - `test_report_prompt_contains_all_messages`：断言主席提示含各轮发言。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 3：实现**：实现 `generate_report` 与重试；错误信息集中为常量。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现主席报告生成与单次重试`。

## 任务 6：总流程与调用规模

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_flow.py`

**接口**
- 消费：任务 1-5 的全部能力。
- 产出：`run_review(document: str, rounds: int = 2, on_message=None) -> dict`：
  1. `rounds` 不在 1-2 时抛 `ValueError`；
  2. 第 1 轮依次陈述；
  3. `rounds=2` 追加第 2 轮交叉辩论；
  4. 调用 `generate_report`；
  5. 返回 `{messages, votes, report, verdict}`。
- 约束：`run_review` 不写数据库；任何阶段异常直接向上抛；不得吞掉 `RuntimeError` 或网络异常。

- [ ] **步骤 1：编写失败测试**：
  - `test_run_review_standard_flow`：第 1、2 轮各 4 条 + 主席 1 条，断言返回四键、8 条消息、4 张票、结论正确、报告五段。
  - `test_run_review_rounds_one_skips_debate`：`rounds=1` 断言 4 条消息、总调用 5 次。
  - `test_run_review_rounds_two_call_count_is_nine`：标准流程总调用 9 次。
  - `test_run_review_report_retry_adds_call`：第一次报告非法，总调用 10 次。
  - `test_run_review_invalid_rounds_raises`：`rounds=0`、`rounds=3` 抛 `ValueError`，零调用。
  - `test_run_review_failure_propagates_without_result`：主席两次非法，断言抛异常而非返回部分字典。
  - `test_run_review_verdict_matches_votes`：对返回票调用 `compute_verdict`，断言与返回结论一致。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 3：实现**：按七步流程编排；组装返回字典。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 完成评审会总流程与报告生成`。

## 任务 7：调度层验收

**文件**
- 不新增文件；必要时修正前六个任务。

**接口**
- 消费：任务 1-6 的全部产物。
- 产出：可被接口层直接调用的稳定 `run_review` 契约。

- [ ] **步骤 1：全量运行**：`python -m pytest tests/test_orchestration_rounds.py tests/test_orchestration_report.py tests/test_orchestration_flow.py -q`。
- [ ] **步骤 2：调用规模核对**：对照 PRD §4.6，逐项确认 `rounds=1` 为 5、`rounds=2` 为 9、报告重试 +1；顺序上下文已由任务 2 证明。
- [ ] **步骤 3：无数据库核对**：断言 `run_review` 不调用 `database` 写函数；写库只发生在 `run_review_session`，且模型调用期间不持有连接。
- [ ] **步骤 4：提交**：若步骤 1-3 有修正，提交信息 `test: 完成评审流程调用规模验收`；无修正则跳过。
