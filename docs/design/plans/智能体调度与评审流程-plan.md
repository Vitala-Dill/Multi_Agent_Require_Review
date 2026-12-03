# 智能体调度与评审流程 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码。

**目标**：在现有 `agent/agent_service.py` 上实现 PRD 的完整评审会流程：4 位评审独立陈述、交叉辩论（支持追加一轮）、主席提炼 1-6 个议题、4 位评审逐议题投票、2:2 平票时主席裁决、程序计票、主席撰写报告。流程结束时返回 `{messages, issues, votes, report, verdict}`，不写数据库。

**架构**：调度层只负责编排与校验，不做持久化。每次模型调用都经过 `call_agent(agent_key, stage, user_prompt)`（测试替身的注入点）。同轮 4 位评审使用线程池并行，结果按固定角色顺序回收。模型输出统一经 JSON 解析与字段校验，校验失败按“每类重试 1 次”处理；仍失败抛 `AgentOutputError`，由接口层转为 502 并标记会话失败。

**技术栈**：Python 3.10+、`concurrent.futures.ThreadPoolExecutor`、`requests`（沿用现有 `call_claude`）、标准库 `json`。

**需求基线**：`docs/PROJECT_PRD_V1.md` §4.2（流程）、§4.3（五阶段）、§4.6（调用规模）、§6.2（可靠性）、§10.1（单元测试）、AC-03 至 AC-12、AC-15 至 AC-18、AC-21。

**前置计划**：测试基础设施、提示词模板、计票规则、报告与导出。
**后续计划**：接口层、文档与配置同步。

## 全局约束

- 语言：错误信息、注释中文。
- 角色 key：`product`、`architect`、`tester`、`ux`；主席 `moderator`；并行结果顺序固定为 `product`、`architect`、`tester`、`ux`。
- 阶段名固定：`round1`、`round2`、`round3`、`issues`、`vote`、`tiebreak`、`report`（供测试替身定位）。
- 枚举：严重程度 `blocking` / `important` / `general`；投票 `agree` / `conditional` / `oppose`；议题结果 `passed` / `conditional` / `rejected`；结论 `通过` / `有条件通过` / `不通过`。
- 议题数量：1-6；空列表或超过 6 个重试一次，仍不合法则失败。
- 票务规则：每议题 4 张评审票；仅 2:2 追加 1 张主席票；主席只能 `agree` / `oppose`。
- 调用规模：标准 14 次；`rounds=1` 为 10 次；`rounds=3` 为 18 次；每个 2:2 议题 +1；每类输出校验重试上限 1 次；网络错误不重试。
- 数据：`run_review` 不写数据库、不导入 `database`；不持有数据库连接。
- 安全：上传文档只作为评审对象；不把 `ANTHROPIC_API_KEY` 写入 Prompt 或返回值。
- 测试：模型调用全部由 `fake_agent` 替身提供；不得发起真实网络请求。
- 文档变更：先自审并向用户呈现复核结论，用户批准后才可 commit / push。

## 复核重点

1. **重试次数失控**：每类校验失败只能重试 1 次，网络错误不得触发重试；由任务 4、5、6 的调用计数用例覆盖。
2. **平票裁决边界**：只有 2:2 触发主席调用，其他票型一律不触发；主席返回 `conditional` 必须失败；由任务 6 的用例覆盖。
3. **并行结果乱序**：4 位评审并行返回后必须按固定角色顺序组装，否则消息与票数顺序不稳定；由任务 2、5 的顺序用例覆盖。
4. **轮数语义**：`rounds=1/2/3` 必须分别产生 1/2/3 轮发言，`rounds=3` 才追加第三轮；由任务 2、7 的轮数与调用计数用例覆盖。
5. **失败传播与半成品**：任一阶段失败必须向上抛出，不得返回部分结果；由任务 7 的异常传播用例覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `agent/agent_service.py`（修改） | 调用封装、轮次、解析、校验、议题、投票、裁决、报告、总编排 |
| `tests/test_orchestration_rounds.py`（新建） | 轮次与并行顺序 |
| `tests/test_orchestration_parsing.py`（新建） | JSON 解析与议题/选票/裁决校验 |
| `tests/test_orchestration_flow.py`（新建） | 议题重试、投票重试、平票、完整流程与调用计数 |

## 任务 1：调用封装、角色常量与意见格式化

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_rounds.py`

**接口**
- 消费：`agent.prompts.AGENTS`、现有 `call_claude(system_prompt, user_prompt)`。
- 产出：
  - `REVIEWER_KEYS = ["product", "architect", "tester", "ux"]`；`MODERATOR_KEY = "moderator"`。
  - `call_agent(agent_key: str, stage: str, user_prompt: str) -> str`：取 `AGENTS[agent_key]["system"]` 作为系统提示，调用 `call_claude`，返回去空白文本；未知角色抛 `KeyError`；`stage` 仅作为测试与排查定位，不参与业务逻辑。
  - `AgentOutputError(RuntimeError)`：所有“输出无法解析 / 校验不通过”的失败类型。
  - `format_opinions(messages: list[dict]) -> str`：按消息顺序输出 `【第 N 轮 · 角色名】` 加正文，段落之间空行分隔。
- 约束：`call_claude` 的 HTTP 细节保持不变；不得在 `call_agent` 中捕获网络异常。

- [ ] **步骤 1：编写失败测试**：
  - `test_call_agent_uses_role_system_prompt`：替身记录到 `call_agent` 被调用；直接测试 `call_agent` 时用 monkeypatch 替换 `call_claude`，断言收到的系统提示等于 `AGENTS["ux"]["system"]`、用户提示原样传入、返回值去首尾空白。
  - `test_call_agent_unknown_role_raises_key_error`：`agent_key="ceo"` 抛 `KeyError`。
  - `test_format_opinions_order_and_headers`：三条消息格式化后断言“第 1 轮 · 产品经理”等标题顺序与原文完整。
  - `test_reviewer_keys_are_four_reviewers`：断言常量内容与顺序。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_rounds.py -q`。
- [ ] **步骤 3：实现**：增加常量、`call_agent`、`AgentOutputError`、`format_opinions`；保留 `call_claude` 原实现。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_rounds.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 增加模型调用封装与评审角色常量`。

## 任务 2：三轮评审运行器与并行顺序

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_rounds.py`

**接口**
- 消费：任务 1 的 `call_agent`、`format_opinions`；`render_template`。
- 产出：
  - `run_round1(document: str) -> list[dict]`：对 4 位评审并行调用，阶段 `round1`，模板 `round1`；返回 4 条消息，`round=1`。
  - `run_round2(document: str, round1_messages: list[dict]) -> list[dict]`：把第一轮意见格式化进 `$opinions`，阶段 `round2`，模板 `round2`；返回 4 条消息，`round=2`。
  - `run_round3(document: str, previous_messages: list[dict]) -> list[dict]`：把第 1、2 轮全部意见格式化进 `$discussion`，阶段 `round3`，模板 `round3`；返回 4 条消息，`round=3`。
  - 消息字典契约：`round`（整数）、`agent`（key）、`agent_name`（展示名）、`content`（文本）。
- 约束：使用 `ThreadPoolExecutor(max_workers=4)`；按 `REVIEWER_KEYS` 顺序提交与回收；任一任务异常向上抛出；不得在并行线程内写共享可变状态（除收集结果）。

- [ ] **步骤 1：编写失败测试**：
  - `test_run_round1_produces_four_messages_in_order`：替身为四位评审各排一条响应，断言 4 条消息的角色顺序、`round=1`、展示名正确。
  - `test_run_round1_prompts_contain_document`：断言四次调用的用户提示都包含文档正文。
  - `test_run_round2_includes_round1_opinions`：断言 `$opinions` 位置出现第一轮四段正文，且不含第二轮内容。
  - `test_run_round3_includes_rounds_one_and_two`：断言第 1、2 轮正文都出现。
  - `test_round_runners_are_parallel`：替身为四位评审排队的响应都是等待同一个 `Barrier(4)` 的无参可调用对象；若实现为串行会因屏障超时而失败，断言四个调用都到达屏障。
  - `test_round_runner_propagates_failure`：某角色排队 `RuntimeError`，断言整轮抛出该异常。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_rounds.py -q`。
- [ ] **步骤 3：实现**：用线程池提交 4 个 `call_agent` 任务，按角色顺序收集；渲染模板；组装消息。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_rounds.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现三轮评审并行运行器`。

## 任务 3：JSON 解析与议题校验

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_parsing.py`

**接口**
- 消费：任务 1 的 `AgentOutputError`；`agent.prompts.AGENTS` 的角色 key。
- 产出：
  - `parse_json_object(text: str) -> dict`：
    - 去掉首尾空白；
    - 若以 Markdown 代码围栏开头（三反引号，可带 json 标记），去掉围栏行与结尾围栏；
    - 若仍不以 `{` 开头，截取第一个 `{` 到最后一个 `}`；
    - `json.loads` 后必须是字典，否则抛 `AgentOutputError("模型输出不是有效的 JSON 对象")`。
  - `normalize_issues(payload: dict) -> list[dict]`：
    - `payload["issues"]` 必须是列表；长度必须在 1-6；
    - 空列表错误信息固定为 `未能提炼出可表决议题，请重试`；
    - 超过 6 个错误信息为 `议题数量超过 6 个`；
    - 每项必须含非空 `title`、`description`、`proposed_resolution`；`severity` 必须是三种枚举；`source_agents` 必须是非空列表且元素都在四位评审 key 中；
    - `seq` 忽略模型值，按列表顺序重排为 1..N；
    - 返回归一化议题列表，字段为 `seq`、`title`、`description`、`severity`、`proposed_resolution`、`source_agents`。
  - 所有校验失败抛 `AgentOutputError`，信息使用中文并指出具体问题。
- 约束：不得因为模型给出的 `seq` 不连续而重试（程序重排即可）；不得接受带解释文字的“半个 JSON”。

- [ ] **步骤 1：编写失败测试**：
  - `test_parse_plain_json`：直接 JSON 对象解析成功。
  - `test_parse_json_with_code_fence`：用三反引号 json 围栏包裹解析成功。
  - `test_parse_json_with_surrounding_prose`：前后有解释文字时截取花括号解析成功。
  - `test_parse_invalid_json_raises_agent_error`：非 JSON 抛 `AgentOutputError`。
  - `test_parse_json_array_raises`：顶层是数组抛错。
  - `test_normalize_valid_issues`：3 个议题返回 `seq=1,2,3`，字段齐全。
  - `test_normalize_ignores_model_seq`：模型给出 `seq=0,5`，返回仍为 1、2。
  - `test_normalize_empty_raises_exact_message`：空列表抛错，信息完全等于“未能提炼出可表决议题，请重试”。
  - `test_normalize_more_than_six_raises`：7 个议题抛错，信息包含“6”。
  - `test_normalize_six_is_allowed`：6 个议题成功。
  - `test_normalize_invalid_severity_raises`：`critical` 抛错。
  - `test_normalize_empty_source_agents_raises`：空列表抛错。
  - `test_normalize_invalid_source_agent_raises`：`ceo` 抛错。
  - `test_normalize_dedupes_source_agents`：重复 key 去重且保持首次出现顺序。
  - `test_normalize_missing_field_raises`：缺 `description` 抛错。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_parsing.py -q`。
- [ ] **步骤 3：实现**：实现解析与归一化；错误信息集中为常量便于测试。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_parsing.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现模型 JSON 解析与议题校验`。

## 任务 4：议题提炼与单次重试

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_flow.py`

**接口**
- 消费：任务 1 的 `call_agent`、任务 3 的 `parse_json_object` 与 `normalize_issues`；`render_template`。
- 产出：
  - `extract_issues(document: str, messages: list[dict]) -> list[dict]`：
    1. 用 `issue_extraction` 模板渲染（`$document`、`$discussion`），调用主席，阶段 `issues`；
    2. 解析与归一化；
    3. 若抛 `AgentOutputError`，用 `issue_extraction_retry` 模板（增加 `$problem`）再调用一次；
    4. 第二次仍失败则抛出第二次的错误。
  - 网络异常（`requests` 异常或缺少 API Key 的 `RuntimeError`）不进入重试。
- 约束：重试只针对输出校验失败；调用次数最多 2 次。

- [ ] **步骤 1：编写失败测试**：
  - `test_extract_issues_success_first_try`：替身返回合法 JSON，断言议题列表正确、调用 1 次、用户提示含文档与全部发言。
  - `test_extract_issues_retries_after_invalid_json`：第一次返回非 JSON、第二次合法，断言返回成功且调用 2 次，第二次提示含问题说明。
  - `test_extract_issues_retries_after_empty_list`：第一次空议题、第二次 2 个议题，断言成功、调用 2 次。
  - `test_extract_issues_fails_after_two_empty`：两次空议题，断言抛 `AgentOutputError`，信息为“未能提炼出可表决议题，请重试”，调用 2 次。
  - `test_extract_issues_more_than_six_retried`：第一次 7 个、第二次 6 个，断言成功。
  - `test_extract_issues_network_error_not_retried`：替身抛 `requests.Timeout`，断言调用 1 次并原样抛出。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 3：实现**：抽取 `ask_json` 辅助函数，接收首次提示、重试提示构造器与校验器；仅捕获 `AgentOutputError` 重试一次。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现议题提炼与单次重试`。

## 任务 5：逐议题投票与选票校验

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_parsing.py`、`tests/test_orchestration_flow.py`

**接口**
- 消费：任务 1-4 的调用、解析、重试能力；`render_template("voting")`、`render_template("retry_note")`。
- 产出：
  - `render_issues_for_prompt(issues: list[dict]) -> str`：按 `seq` 输出编号议题摘要（序号、标题、描述、严重程度、建议方案、提出者），顺序稳定。
  - `validate_ballot(payload: dict, expected_seqs: list[int]) -> list[dict]`：
    - `payload["votes"]` 必须是列表；
    - 每个 `issue_seq` 必须是整数且在期望集合内；
    - 每个议题恰好 1 票，不得重复、不得遗漏、不得有额外议题；
    - `vote` 必须是三种枚举；
    - `reason` 去空白后非空，且不能恰好等于“同意”“有条件同意”“反对”；
    - 返回按 `issue_seq` 升序的 `[{issue_seq, vote, reason}]`。
  - `collect_votes(document: str, issues: list[dict]) -> list[dict]`：
    - 对 4 位评审并行调用，每人仅 1 次调用提交全部议题选票，阶段 `vote`；
    - 票数校验失败时对**该评审**重试 1 次（提示追加 `retry_note`），仍失败则抛出；
    - 返回扁平票列表，每项增加 `agent`、`agent_name`，`is_tiebreak=False`；
    - 投票提示只含文档与议题摘要，不含其他评审意见或票数。
- 约束：不得把投票拆成“每个议题一次调用”；不得让评审看到他人投票。

- [ ] **步骤 1：编写失败测试**：
  - `test_validate_ballot_accepts_complete_ballot`：3 个议题、3 张合法票通过并按序返回。
  - `test_validate_ballot_missing_issue_raises`：少一个议题抛错，信息指出缺失序号。
  - `test_validate_ballot_duplicate_issue_raises`：重复议题抛错。
  - `test_validate_ballot_extra_issue_raises`：多出未定义议题抛错。
  - `test_validate_ballot_invalid_vote_raises`：`abstain` 抛错。
  - `test_validate_ballot_empty_reason_raises`：空白理由抛错。
  - `test_validate_ballot_label_only_reason_raises`：理由仅为“同意”抛错。
  - `test_collect_votes_calls_each_reviewer_once`：3 个议题时总调用 4 次，每次提示包含全部 3 个 `issue_seq`。
  - `test_collect_votes_excludes_other_votes`：断言投票提示不含其他角色的投票理由。
  - `test_collect_votes_retries_one_reviewer`：`product` 第一次缺票、第二次完整，断言总调用 5 次且最终 4 位评审各 3 票。
  - `test_collect_votes_fails_after_retry`：`product` 两次非法，断言抛 `AgentOutputError` 且不再调用其他角色的后续重试。
  - `test_collect_votes_order_is_stable`：并行完成顺序打乱时，返回票按角色固定顺序与议题序号排列。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_parsing.py tests/test_orchestration_flow.py -q`。
- [ ] **步骤 3：实现**：实现议题摘要、选票校验与并行收集；每人重试一次；返回扁平票列表。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_parsing.py tests/test_orchestration_flow.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现逐议题投票与选票校验`。

## 任务 6：平票裁决

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_flow.py`

**接口**
- 消费：任务 5 的票列表；`agent.voting.needs_tiebreak`；`render_template("tiebreak")`、`render_template("retry_note")`。
- 产出：
  - `validate_tiebreak(payload: dict) -> dict`：必须是字典；`vote` 只能是 `agree` 或 `oppose`；`reason` 去空白后非空且不能只写“同意/反对”；返回 `{vote, reason}`。
  - `apply_tiebreaks(document: str, issues: list[dict], votes: list[dict]) -> tuple[list[dict], list[dict]]`：
    - 对每个 `needs_tiebreak` 为 True 的议题，调用主席一次，阶段 `tiebreak`；提示含文档、议题摘要、该议题 4 张票的角色与理由；
    - 校验失败对该议题重试 1 次；仍失败抛出；
    - 追加一张 `agent="moderator"`、`agent_name="评审主席"`、`is_tiebreak=True` 的票；
    - 把该议题的 `chair_note` 设为 `主席裁决：<reason>`；非平票议题 `chair_note` 保持 None；
    - 返回更新后的议题副本与追加后的票列表（不修改入参）。
- 约束：只对 2:2 议题调用主席；主席票不得为 `conditional`；不得重新计票。

- [ ] **步骤 1：编写失败测试**：
  - `test_no_tiebreak_no_chair_call`：无 2:2 议题时主席零调用、票数不变。
  - `test_two_two_triggers_one_chair_call`：一个 2:2 议题调用一次，追加主席票，`chair_note` 以“主席裁决：”开头。
  - `test_multiple_two_two_triggers_per_issue`：两个 2:2 议题调用两次，各追加一票。
  - `test_chair_conditional_is_invalid`：主席返回 `conditional`，重试一次后仍非法则抛 `AgentOutputError`。
  - `test_chair_reason_cannot_be_label_only`：理由仅为“同意”时判非法。
  - `test_tiebreak_retry_once`：第一次非法、第二次合法，断言该议题调用 2 次且成功。
  - `test_non_tiebreak_votes_ignored`：3 同意 + 1 反对议题不调用主席且无主席票。
  - `test_inputs_not_mutated`：调用前后原议题与票列表不变。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 3：实现**：按议题分组票、判断平票、调用主席、校验、追加；返回副本。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现 2:2 平票主席裁决`。

## 任务 7：总流程、计票与报告

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_orchestration_flow.py`

**接口**
- 消费：任务 1-6 的全部能力；`agent.voting.count_issue`、`document_verdict`；`reporting.build_tally_text(issues, votes, verdict)`；`render_template("final_report")`。
- 产出：
  - `build_report(document, messages, issues, votes, verdict) -> str`：用 `final_report` 模板渲染，调用主席，阶段 `report`；返回去空白文本；空文本抛 `AgentOutputError("主席报告为空")`。
  - `run_review(document: str, rounds: int = 2) -> dict`：
    1. `rounds` 不在 1-3 时抛 `ValueError`；
    2. 第 1 轮陈述；
    3. `rounds>=2` 追加第 2 轮；
    4. `rounds>=3` 追加第 3 轮；
    5. 提炼议题；
    6. 4 位评审投票；
    7. 2:2 裁决；
    8. 对每个议题调用 `count_issue` 写入 `result`；
    9. 调用 `document_verdict` 得到结论；
    10. 生成报告；
    11. 返回 `{messages, issues, votes, report, verdict}`。
  - 议题最终字段增加 `result`（字符串）与 `chair_note`（字符串或 None）；票数保持扁平列表。
- 约束：`run_review` 不写数据库；任何阶段异常直接向上抛；不得吞掉 `AgentOutputError` 或网络异常。

- [ ] **步骤 1：编写失败测试**：
  - `test_run_review_standard_flow`：为 7 个阶段配置替身响应（第 1、2 轮各 4 条，议题 2 个，投票 8 张，报告 1 条），断言返回五键、4+4 条消息、2 个议题含 `result`、8 张票、结论与票数一致、报告非空。
  - `test_run_review_rounds_one_skips_debate`：`rounds=1` 断言只有 4 条 `round=1` 消息、总调用 10 次、仍完成议题/投票/报告。
  - `test_run_review_rounds_three_adds_third_round`：`rounds=3` 断言 12 条消息、总调用 18 次。
  - `test_run_review_standard_call_count_is_14`：标准流程总调用 14 次。
  - `test_run_review_tiebreak_adds_call`：构造一个 2:2 议题，断言总调用 15 次、该议题结果为 `passed` 或 `rejected` 且含主席票。
  - `test_run_review_invalid_rounds_raises`：`rounds=0` 与 `rounds=4` 抛 `ValueError`，且零调用。
  - `test_run_review_verdict_matches_voting_rules`：阻断级 `passed` 议题时结论为“不通过”。
  - `test_run_review_report_prompt_contains_verdict_and_tally`：断言报告调用提示包含程序结论与该议题结果。
  - `test_run_review_failure_propagates_without_result`：投票阶段抛 `AgentOutputError`，断言异常抛出而非返回部分字典。
  - `test_run_review_issue_results_match_count_issue`：对每个议题用返回票数重新调用 `count_issue`，断言与返回的 `result` 一致。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 3：实现**：按十一步流程编排；计算议题结果与文档结论；调用报告模板；组装返回字典。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_orchestration_flow.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 完成评审会总流程与报告生成`。

## 任务 8：调度层验收

**文件**
- 不新增文件；必要时修正前七个任务。

**接口**
- 消费：任务 1-7 的全部产物。
- 产出：可被接口层直接调用的稳定 `run_review` 契约。

- [ ] **步骤 1：全量运行**：`python -m pytest tests/test_orchestration_rounds.py tests/test_orchestration_parsing.py tests/test_orchestration_flow.py -q`。
- [ ] **步骤 2：调用规模与性能核对**：对照 PRD §4.6 表格，逐项确认标准 14、`rounds=1` 10、`rounds=3` 18、平票 +1、重试不计入基础次数；同轮并行已由任务 2 证明，端到端墙钟时间依赖外部模型，本计划以调用次数、并行度与超时配置验收，不做固定时长的自动化测试。
- [ ] **步骤 3：无数据库核对**：断言 `agent/agent_service.py` 不导入 `database`，测试期间结果表始终为空（仅数据层测试会写入）。
- [ ] **步骤 4：提交**：若步骤 1-3 有修正，提交信息 `test: 完成评审流程调用规模验收`；无修正则跳过。
