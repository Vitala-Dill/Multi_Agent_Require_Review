# 计票规则 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码。

**目标**：把 PRD §4.3 阶段 5 的票数规则实现为无 IO 的纯函数，保证同一组投票永远得到同一议题结果与文档结论，且任何模型输出都无法改写计票。

**架构**：新增 `agent/voting.py`，只依赖 Python 标准库与字典契约。议题级计票、平票判定、票型统计、文档级结论文档全部为纯函数，不读写数据库、不调用模型。所有输入校验失败以 `ValueError` 表达，供上层转换为评审失败。

**技术栈**：Python 3.10+。

**需求基线**：`docs/PROJECT_PRD_V1.md` §4.3 阶段 5（计票规则）、§2.1（投票结果确定可核对）、§10.1（计票单元测试）、AC-04 至 AC-10、AC-16、AC-17。

**前置计划**：测试基础设施。
**后续计划**：报告与导出、智能体调度与评审流程、接口层。

## 全局约束

- 语言：错误信息、注释中文。
- 枚举：投票 `agree` / `conditional` / `oppose`；议题结果 `passed` / `conditional` / `rejected`；严重程度 `blocking` / `important` / `general`；结论 `通过` / `有条件通过` / `不通过`。
- 票务规则：每个议题恰好 4 张评审票；仅同意=2 且反对=2 时存在 1 张主席票；主席票只能 `agree` 或 `oppose`。
- 计票必须由程序执行，任何函数都不得接受或返回“模型算出的结论”。
- 纯函数：不导入 `database`、`requests`、`agent.agent_service`；不读环境变量。
- 测试：穷举 4 票的全部有效组合；不得发起网络请求。
- 文档变更：先自审并向用户呈现复核结论，用户批准后才可 commit / push。

## 复核重点

1. **全部票型覆盖**：4 票的同意/有条件/反对组合必须全部有确定结果；由任务 2 的穷举用例覆盖。
2. **平票只在 2:2 触发**：4 张 `conditional`、1 同意 + 1 反对 + 2 有条件等不得触发主席票；由任务 2、3 的边界用例覆盖。
3. **主席票合法性**：主席投 `conditional` 或缺失主席票时必须报错，不能静默给出结果；由任务 2 的异常用例覆盖。
4. **文档结论优先级**：阻断级 `passed` 必须压过其他所有情况；由任务 3 的优先级用例覆盖。
5. **布尔与整数混用**：数据库读回的 `is_tiebreak` 必须按布尔处理，避免 `0/1` 与 `False/True` 判断不一致；由任务 1 的票型统计用例覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `agent/voting.py`（新建） | 枚举常量、票型统计、平票判定、议题计票、文档结论 |
| `tests/test_voting.py`（新建） | 穷举组合与异常用例 |

## 任务 1：枚举常量与票型统计

**文件**
- 新建：`agent/voting.py`
- 测试：`tests/test_voting.py`

**接口**
- 消费：无。
- 产出：
  - 常量：`VOTE_OPTIONS = ("agree", "conditional", "oppose")`、`ISSUE_RESULTS = ("passed", "conditional", "rejected")`、`SEVERITIES = ("blocking", "important", "general")`、`VERDICTS = ("通过", "有条件通过", "不通过")`。
  - `issue_tally(votes: list[dict]) -> dict[str, int]`：返回 `agree`、`conditional`、`oppose`、`reviewer`、`tiebreak` 五个键；`reviewer` 为普通票总数，`tiebreak` 为主席票数量。
  - 票数字典契约：每张票含 `vote`（枚举字符串）与 `is_tiebreak`（布尔）；函数对未知投票值抛 `ValueError`。
- 约束：统计不看 `reason`；不修改入参。

- [ ] **步骤 1：编写失败测试**：
  - `test_tally_counts_four_reviewer_votes`：2 同意、1 有条件、1 反对，断言三键分别为 2/1/1，`reviewer=4`、`tiebreak=0`。
  - `test_tally_counts_tiebreak_separately`：4 张普通票加 1 张 `is_tiebreak=True` 的主席票，断言 `reviewer=4`、`tiebreak=1`，且主席票不进入三键统计。
  - `test_tally_accepts_integer_tiebreak`：`is_tiebreak` 为 0/1 时，0 视为普通票、1 视为主席票。
  - `test_tally_rejects_unknown_vote`：投票值为 `abstain` 时抛 `ValueError`。
  - `test_tally_does_not_mutate_input`：调用前后入参列表与字典内容一致。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 3：实现**：在 `agent/voting.py` 定义常量与 `issue_tally`；用 `bool(vote.get("is_tiebreak", False))` 归一化。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 新增计票枚举与票型统计`。

## 任务 2：平票判定与议题级计票

**文件**
- 修改：`agent/voting.py`
- 测试：`tests/test_voting.py`

**接口**
- 消费：任务 1 的 `issue_tally`。
- 产出：
  - `needs_tiebreak(votes: list[dict]) -> bool`：当且仅当普通评审票恰好 4 张、同意=2、反对=2 时返回 True；其余一律 False。
  - `count_issue(votes: list[dict]) -> str`：
    - 普通票必须恰好 4 张，否则 `ValueError("每个议题必须有 4 张评审票")`。
    - 同意 ≥ 3 → `passed`。
    - 反对 ≥ 3 → `rejected`。
    - 同意=2 且反对=2 → 必须存在恰好 1 张主席票；主席 `agree` → `passed`，`oppose` → `rejected`；主席票缺失、多于 1 张、为 `conditional` 或其他值 → `ValueError`。
    - 其他情况 → `conditional`。
    - 非 2:2 却出现主席票 → `ValueError("仅 2:2 平票允许主席票")`。
- 约束：不得把 `conditional` 当作反对；不得因平票未裁决而返回 `conditional`。

- [ ] **步骤 1：编写失败测试**：
  - `test_agree_four_passes`：4 同意 → `passed`。
  - `test_agree_three_passes`：3 同意 + 1 反对 → `passed`；3 同意 + 1 有条件 → `passed`。
  - `test_oppose_three_rejects`：3 反对 + 1 同意 → `rejected`；3 反对 + 1 有条件 → `rejected`。
  - `test_four_conditional_is_conditional`：4 有条件 → `conditional`，且 `needs_tiebreak` 为 False。
  - `test_mixed_without_tiebreak_is_conditional`：1 同意 + 1 反对 + 2 有条件 → `conditional`；2 同意 + 2 有条件 → `conditional`；1 同意 + 3 有条件 → `conditional`。
  - `test_two_two_requires_tiebreak`：2:2 且无主席票 → `ValueError`。
  - `test_two_two_chair_agree_passes`：2:2 + 主席 `agree` → `passed`。
  - `test_two_two_chair_oppose_rejects`：2:2 + 主席 `oppose` → `rejected`。
  - `test_two_two_chair_conditional_rejected`：2:2 + 主席 `conditional` → `ValueError`。
  - `test_two_two_multiple_tiebreak_rejected`：2:2 + 两张主席票 → `ValueError`。
  - `test_tiebreak_when_not_two_two_rejected`：3 同意 + 1 反对 + 一张主席票 → `ValueError`。
  - `test_wrong_reviewer_count_rejected`：3 张普通票或 5 张普通票 → `ValueError`。
  - `test_needs_tiebreak_false_for_other_shapes`：4 有条件、1+1+2、3+1 均为 False；2:2 为 True。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 3：实现**：先统计普通票与主席票；校验普通票数量；按规则分支；2:2 分支单独校验主席票数量与取值。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现议题级计票与平票裁决规则`。

## 任务 3：文档级结论

**文件**
- 修改：`agent/voting.py`
- 测试：`tests/test_voting.py`

**接口**
- 消费：议题列表，每项至少含 `severity` 与 `result`。
- 产出：`document_verdict(issues: list[dict]) -> str`：
  - 议题为空 → `ValueError("议题列表不能为空")`。
  - 任一 `severity == "blocking"` 且 `result == "passed"` → `不通过`。
  - 否则，若存在任一 `result == "conditional"`，或存在任一 `severity == "important"` 且 `result == "passed"` → `有条件通过`。
  - 其他情况 → `通过`。
  - `severity` 或 `result` 不在枚举内 → `ValueError`。
- 约束：阻断级 `rejected` 不触发“不通过”；一般级 `passed` 不触发“有条件通过”；不要读取票数。

- [ ] **步骤 1：编写失败测试**：
  - `test_blocking_passed_is_reject`：一个阻断级 `passed` + 若干一般级 `rejected` → `不通过`。
  - `test_blocking_passed_dominates_conditional`：阻断级 `passed` 同时存在有条件议题 → 仍为 `不通过`。
  - `test_important_passed_is_conditional`：无阻断级通过，但重要级 `passed` → `有条件通过`。
  - `test_any_conditional_is_conditional`：只有一般级议题，其中一个 `conditional` → `有条件通过`。
  - `test_all_rejected_or_general_passed_is_pass`：一般级全部 `passed`、阻断级全部 `rejected`、重要级全部 `rejected` → `通过`。
  - `test_blocking_conditional_is_conditional`：阻断级 `conditional`、无阻断级 `passed` → `有条件通过`。
  - `test_empty_issues_rejected`：空列表 → `ValueError`。
  - `test_unknown_severity_rejected`：`severity="critical"` → `ValueError`。
  - `test_unknown_result_rejected`：`result="pending"` → `ValueError`。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 3：实现**：先校验枚举，再按优先级判断；返回固定中文字符串常量。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现文档级结论规则`。

## 任务 4：穷举回归与规则表验收

**文件**
- 测试：`tests/test_voting.py`（追加穷举用例）
- 修改：`agent/voting.py`（仅在穷举暴露问题时）

**接口**
- 消费：任务 1-3 的全部函数。
- 产出：与 PRD 计票规则表逐行对应的穷举证明。

- [ ] **步骤 1：编写穷举测试**：
  - `test_all_four_vote_combinations`：枚举 4 张普通票在三种取值下的全部 81 种组合；对每种组合，先判断是否 2:2；非 2:2 断言 `count_issue` 与“同意≥3 通过 / 反对≥3 否决 / 其他有条件”的独立期望一致；2:2 断言缺少主席票时抛 `ValueError`，分别补 `agree` 与 `oppose` 后得到 `passed` 与 `rejected`。
  - `test_tally_totals_always_four`：穷举中每种组合的 `issue_tally` 普通票总数恒为 4。
  - `test_document_verdict_matrix`：遍历严重程度三值 × 结果三值的 9 种议题组合（单议题），断言与 PRD §4.3 文档级规则一致。
- [ ] **步骤 2：运行测试**：`python -m pytest tests/test_voting.py -q`；预期通过；若失败，修正实现而非放宽断言。
- [ ] **步骤 3：全量运行**：`python -m pytest tests/test_voting.py -q`。
- [ ] **步骤 4：提交**：提交信息 `test: 穷举验证计票规则全组合`。
