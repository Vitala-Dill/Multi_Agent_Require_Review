# 投票规则与结论校验 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码。

**目标**：在 `agent/agent_service.py` 中把“4 张模拟票的校验”和“文档级结论计算”实现为无 IO 的纯函数，保证同一组票永远得到同一结论；主席报告中的文字不能改写结论。

**架构**：投票校验与结论计算放在 `agent/agent_service.py` 内，只依赖 Python 标准库与字典契约，不读写数据库、不调用模型、不读环境变量。投票校验负责 4 张票的数量、角色顺序、枚举与理由；结论计算只读取 4 张票的 `vote` 字段。所有输入校验失败以 `RuntimeError` 表达，供上层转换为评审失败。

**技术栈**：Python 3.10+。

**需求基线**：`docs/PROJECT_PRD_V1.md` §4.3 阶段 3-4（模拟投票与结论规则）、§4.5（投票 JSON 结构）、§2.1（投票结果确定可核对）、AC-04 至 AC-08、AC-14 至 AC-16、AC-19。

**前置计划**：测试基础设施。
**后续计划**：智能体调度与评审流程、报告与导出、接口层。

## 全局约束

- 语言：错误信息、注释中文。
- 投票枚举：`通过` / `有条件通过` / `不通过`；结论字符串相同。
- 角色顺序：`product`、`architect`、`tester`、`ux`；展示名：产品经理、系统架构师、测试工程师、用户体验设计师。
- 票数：每次评审恰好 4 张；不得重复、缺失或增加角色。
- 结论规则：不通过 ≥ 2 → 不通过；否则有条件通过 ≥ 1 → 有条件通过；否则 → 通过。
- 纯函数：`validate_votes` / `compute_verdict` 不读写数据库、不调用模型、不读环境变量。
- 测试：穷举关键票型；不得发起网络请求。
- 文档变更：先自审并向用户呈现复核结论，用户批准后才可 commit / push。

## 复核重点

1. **票数不完整**：3 张、5 张、重复角色、顺序错误都必须拒绝，不能静默补齐；由任务 1 的用例覆盖。
2. **理由为空或只写标签**：必须拒绝，否则报告失去可读性；由任务 1 的用例覆盖。
3. **结论优先级**：不通过 ≥ 2 必须优先于有条件通过；由任务 2 的边界用例覆盖。
4. **模型文字不得参与结论**：`compute_verdict` 只读 `vote`，不得读取报告正文或 `reason`；由任务 2 的用例覆盖。
5. **枚举大小写与空白**：先去除首尾空白，再严格匹配中文枚举；不得接受近义词；由任务 1 的用例覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `agent/agent_service.py`（修改） | 枚举常量、投票解析与校验、结论计算 |
| `tests/test_voting.py`（新建） | 票数、角色、枚举、理由、结论组合 |

## 任务 1：枚举常量与投票校验

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_voting.py`

**接口**
- 产出：
  - `VOTE_OPTIONS = ("通过", "有条件通过", "不通过")`。
  - `REVIEWER_KEYS = ["product", "architect", "tester", "ux"]`。
  - 角色展示名取自 `agent.prompts.AGENTS[agent]["name"]`。
  - `REASON_LABELS = frozenset({"通过", "有条件通过", "不通过"})`。
  - `validate_votes(payload: dict) -> list[dict]`：
    - `payload` 必须是字典且含 `votes` 列表；
    - `votes` 必须恰好 4 项；
    - 每项含 `agent`、`vote`、`reason`；
    - `agent` 集合必须等于 `REVIEWER_KEYS`，不得重复；返回时按固定顺序排序；
    - `vote` 去空白后必须属于 `VOTE_OPTIONS`；
    - `reason` 去空白后非空，且不能恰好等于任一投票标签；
    - 返回规范化列表：`agent`、`agent_name`、`vote`、`reason`。
  - 所有失败抛 `RuntimeError`，信息使用中文并指出具体问题。
- 约束：不修改入参；不读取 `payload` 中的其他字段。

- [ ] **步骤 1：编写失败测试**：
  - `test_validate_accepts_four_in_order`：4 张合法票通过，`agent_name` 正确。
  - `test_validate_rejects_missing_votes_key`：无 `votes` 抛错。
  - `test_validate_rejects_non_list`：`votes` 为字典抛错。
  - `test_validate_rejects_three_votes`：3 张抛错，信息含“4”。
  - `test_validate_rejects_five_votes`：5 张抛错。
  - `test_validate_rejects_duplicate_agent`：重复 `product` 抛错。
  - `test_validate_sorts_to_fixed_order`：输入顺序打乱，返回结果仍按 product/architect/tester/ux 排列。
  - `test_validate_rejects_unknown_agent`：`ceo` 抛错。
  - `test_validate_rejects_invalid_vote`：`弃权`、`agreed` 抛错。
  - `test_validate_rejects_vote_with_whitespace`：`" 通过 "` 不被接受。
  - `test_validate_rejects_empty_reason`：空白理由抛错。
  - `test_validate_rejects_label_only_reason`：理由仅为“通过”或“不通过”抛错。
  - `test_validate_does_not_mutate_input`：调用前后入参一致。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 3：实现**：定义常量与 `validate_votes`；逐项校验并构造返回列表。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现模拟投票校验规则`。

## 任务 2：文档级结论计算

**文件**
- 修改：`agent/agent_service.py`
- 测试：`tests/test_voting.py`

**接口**
- 消费：任务 1 的 `VOTE_OPTIONS`。
- 产出：`compute_verdict(votes: list[dict]) -> str`：
  - 必须恰好 4 张票，否则 `RuntimeError`；
  - 每张票的 `vote` 必须在枚举内，否则 `RuntimeError`；
  - 不通过票 ≥ 2 → `不通过`；
  - 否则有条件通过票 ≥ 1 → `有条件通过`；
  - 否则 → `通过`。
- 约束：只读取 `vote`，不得读取 `reason`、报告正文或任何模型文字；不修改入参。

- [ ] **步骤 1：编写失败测试**：
  - `test_four_pass_is_pass`：4 通过 → `通过`。
  - `test_one_conditional_is_conditional`：1 有条件 + 3 通过 → `有条件通过`。
  - `test_four_conditional_is_conditional`：4 有条件 → `有条件通过`。
  - `test_two_oppose_is_reject`：2 不通过 + 2 通过 → `不通过`。
  - `test_three_oppose_is_reject`：3 不通过 + 1 通过 → `不通过`。
  - `test_two_oppose_dominates_conditional`：2 不通过 + 2 有条件 → `不通过`。
  - `test_one_oppose_with_conditional`：1 不通过 + 1 有条件 + 2 通过 → `有条件通过`。
  - `test_four_oppose_is_reject`：4 不通过 → `不通过`。
  - `test_wrong_count_raises`：3 张或 5 张抛错。
  - `test_invalid_vote_raises`：`弃权` 抛错。
  - `test_reason_does_not_affect_verdict`：同样 4 张票，只改 `reason`，结论不变。
  - `test_input_not_mutated`：调用前后一致。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 3：实现**：校验数量与枚举；统计三种票型；按优先级返回固定中文常量。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现文档级结论规则`。

## 任务 3：关键组合穷举与规则表验收

**文件**
- 测试：`tests/test_voting.py`（追加穷举用例）
- 修改：`agent/agent_service.py`（仅在穷举暴露问题时）

**接口**
- 消费：任务 1-2 的全部函数。
- 产出：与 PRD 结论规则表逐行对应的穷举证明。

- [ ] **步骤 1：编写穷举测试**：
  - `test_all_key_vote_combinations`：枚举 4 张票在三种取值下的 81 种组合；对每种组合断言 `compute_verdict` 与独立期望一致：不通过数 ≥ 2 → 不通过；否则有条件数 ≥ 1 → 有条件通过；否则通过。
  - `test_verdict_distribution`：统计 81 种组合中三种结论的数量，断言均大于 0，且“不通过”组合数等于 `1 + 4 + 6 + 4 + 1` 的补集计算值（实现时以规则为准，不硬编码错误值）。
  - `test_validate_then_compute_roundtrip`：对每种合法组合构造 4 票，先 `validate_votes` 再 `compute_verdict`，断言不抛错且结论稳定。
- [ ] **步骤 2：运行测试**：`python -m pytest tests/test_voting.py -q`；若失败，修正实现而非放宽断言。
- [ ] **步骤 3：全量运行**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 4：提交**：提交信息 `test: 穷举验证投票结论规则`。

## 任务 4：规则模块验收

**文件**
- 不新增文件；必要时修正前三个任务。

**接口**
- 消费：任务 1-3 的全部产物。
- 产出：可被调度层与接口层直接依赖的稳定纯函数。

- [ ] **步骤 1：检查依赖**：断言 `validate_votes` 与 `compute_verdict` 不读写数据库、不调用模型、不读取环境变量。
- [ ] **步骤 2：全量运行**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 3：对照 PRD**：逐条核对 §4.3 的结论规则、§4.5 的投票枚举与理由约束；发现不一致先改测试再改实现。
- [ ] **步骤 4：提交**：若步骤 1-3 有修正，提交信息 `test: 完成投票规则模块验收`；无修正则跳过。
