# 报告与导出 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码。

**目标**：新增 `reporting.py`，负责两件事：把 4 张模拟票格式化为确定性的 Markdown 投票汇总表；把会话、各轮发言、投票与最终报告组装成完整 Markdown 导出文件。最终结论由调度层程序计算并追加，`reporting` 不重新推导结论。

**架构**：导出文件完全由程序拼装，不再次调用模型。`reporting.py` 只读入参、不写数据库、不修改入参。所有 Markdown 表格单元格做竖线与换行转义。主席输出的 `<!--VOTES_JSON-->` 与 JSON 块在调度层已移除，`reporting` 不应再看到它们。

**技术栈**：Python 3.10+；仅使用标准库与 `agent.prompts.AGENTS` 中的角色展示名。

**需求基线**：`docs/PROJECT_PRD_V1.md` §4.4（报告结构）、§8.4（导出顺序）、§9.2 第 5 项（投票汇总区）、§7.3（旧会话）、AC-12、AC-13。

**前置计划**：数据层（数据契约）、提示词模板（角色展示名）、计票规则（投票枚举）。
**后续计划**：智能体调度与评审流程、接口层。

## 全局约束

- 语言：导出内容、表头、占位说明一律中文。
- 投票枚举：`通过` / `有条件通过` / `不通过`；结论字符串相同。
- 角色展示名固定：产品经理、系统架构师、测试工程师、用户体验设计师、评审主席。
- 导出只读：`build_export_markdown` 不得写数据库、不得调用模型、不得修改入参。
- 安全：导出不得包含 `ANTHROPIC_API_KEY` 或任何环境变量值。
- 旧会话：无投票、无结论时仍需导出成功，并给出明确“无投票记录”说明。
- 测试：不得发起网络请求。
- 文档变更：先自审并向用户呈现复核结论，用户批准后才可 commit / push。

## 复核重点

1. **竖线与换行破坏表格**：投票理由包含 `|`、换行时必须转义；由任务 1 的转义用例覆盖。
2. **角色顺序错位**：投票表必须固定为产品经理、系统架构师、测试工程师、用户体验设计师；由任务 1 的顺序用例覆盖。
3. **导出章节顺序**：PRD 规定六段顺序，任何重排都会破坏验收；由任务 3 的顺序用例覆盖。
4. **旧会话导出**：旧会话没有报告或投票数据时不能抛异常；由任务 3 的旧会话用例覆盖。
5. **密钥泄漏**：导出内容不得包含服务端环境变量；由任务 3 的敏感信息用例覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `reporting.py`（新建） | 标签映射、单元格转义、投票汇总表、导出组装 |
| `tests/test_reporting.py`（新建） | 格式化、转义、顺序、旧会话、敏感信息 |

## 任务 1：标签映射、单元格转义与投票汇总表

**文件**
- 新建：`reporting.py`
- 测试：`tests/test_reporting.py`

**接口**
- 消费：`agent.prompts.AGENTS` 的展示名；`agent.agent_service.REVIEWER_KEYS`。
- 产出：
  - 常量映射：`VERDICT_LABELS`（`通过` / `有条件通过` / `不通过` 原样展示）。
  - `escape_cell(text: str) -> str`：把 `|` 转为 `\|`，把换行转为 `<br>`，去掉首尾空白；`None` 转为空字符串。
  - `format_vote_table(votes: list[dict]) -> str`：输出 Markdown 表，列为：专家、投票、理由；按 `REVIEWER_KEYS` 排序；理由转义；空列表返回“无投票记录”。
- 约束：表头与分隔行必须成对出现；不得输出 JSON 或标记。

- [ ] **步骤 1：编写失败测试**：
  - `test_escape_cell_pipe_and_newline`：输入 `a|b\nc`，断言输出 `a\|b<br>c`。
  - `test_escape_cell_none_is_empty`：`None` 返回空字符串。
  - `test_vote_table_header_and_rows`：4 张票，断言表头三列、四行数据、角色顺序正确。
  - `test_vote_table_uses_chinese_labels`：断言“通过”“有条件通过”“不通过”出现。
  - `test_vote_table_escapes_reason`：理由含 `|` 与换行时被转义。
  - `test_vote_table_empty_returns_note`：空投票返回“无投票记录”。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 3：实现**：定义映射与转义；按固定顺序拼装表格；表头使用中文。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 新增投票汇总表格式化与单元格转义`。

## 任务 2：结论与投票数量摘要

**文件**
- 修改：`reporting.py`
- 测试：`tests/test_reporting.py`

**接口**
- 消费：任务 1 的标签；`agent.agent_service.compute_verdict`。
- 产出：`format_conclusion_summary(votes: list[dict], verdict: str) -> str`，输出：
  - `**最终结论：<verdict>**`；
  - `通过 X 票 / 有条件通过 Y 票 / 不通过 Z 票`；
  - 一句固定说明：“结论由程序根据 4 张票按固定规则计算，模型不得改写。”
- 约束：结论由调用方传入并原样展示；函数只统计数量，不重新推导结论；票数为空时输出“无投票记录”。

- [ ] **步骤 1：编写失败测试**：
  - `test_summary_contains_verdict`：传入 `有条件通过`，断言出现该结论。
  - `test_summary_counts_three_types`：2 通过、1 有条件、1 不通过，断言三个数量正确。
  - `test_summary_states_program_calculated`：断言含“程序”“不得改写”。
  - `test_summary_empty_votes`：空列表返回“无投票记录”。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 3：实现**：统计三种票型并拼装固定文本。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 新增结论与投票数量摘要`。

## 任务 3：完整 Markdown 导出

**文件**
- 修改：`reporting.py`
- 测试：`tests/test_reporting.py`

**接口**
- 消费：任务 1-2 的格式化函数；会话、消息、投票。
- 产出：`build_export_markdown(session: dict, messages: list[dict], votes: list[dict]) -> str`，严格按以下顺序输出：
  1. `# 需求评审报告：<title>` 与会议信息（会话 ID、源文件、创建时间、结论、参与角色、评审轮数=消息最大 round）；
  2. 最终结论（`format_conclusion_summary`）；
  3. 投票汇总表（`format_vote_table`）；
  4. 各轮完整发言（按 round 升序、同轮按消息顺序，标题含轮次与角色名）；
  5. 最终报告（`session["final_report"]` 原文）；
  6. 待确认事项与下一步行动：说明“详见最终报告的对应章节；如需调整，请重新上传修订版文档发起评审”。
- 约束：
  - 结论取 `session["verdict"]`，为空时显示“未生成（旧会话）”。
  - 旧会话 `final_report` 为空时，第 5 段显示“未生成评审报告”。
  - 导出不重新调用模型，不修改任何入参；不得包含 `VOTES_JSON` 标记。
  - 文件名由接口层负责，本函数只返回内容。

- [ ] **步骤 1：编写失败测试**：
  - `test_export_section_order`：断言六个章节标题按顺序出现（用标题位置索引比较）。
  - `test_export_meeting_info_fields`：断言标题、会话 ID、文件名、创建时间、结论、五个角色名、轮数出现。
  - `test_export_includes_vote_table`：断言三列表头与四行投票出现。
  - `test_export_includes_all_messages`：断言每条消息内容与“第 N 轮 · 角色名”标题出现。
  - `test_export_includes_final_report_verbatim`：断言报告原文完整出现。
  - `test_export_legacy_session`：`verdict` 与 `final_report` 为 None、投票为空，断言导出成功且含“未生成（旧会话）”“无投票记录”“未生成评审报告”。
  - `test_export_does_not_contain_marker_or_json`：断言输出不含 `VOTES_JSON`、`"votes"`。
  - `test_export_does_not_contain_env_secrets`：临时设置 `ANTHROPIC_API_KEY=secret-test-value`，断言导出内容不含该值。
  - `test_export_does_not_mutate_inputs`：深拷贝前后比较一致。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 3：实现**：按顺序拼装章节；复用任务 1-2；轮数与角色名从消息与 `AGENTS` 获取；旧会话分支加说明。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现完整 Markdown 评审报告导出`。

## 任务 4：导出验收与接口契约确认

**文件**
- 不新增文件；必要时修正前三个任务。

**接口**
- 消费：任务 1-3 的全部函数。
- 产出：接口层可直接调用的稳定导出契约。

- [ ] **步骤 1：全量运行**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 2：与 PRD 对照**：逐条核对 §8.4 的六段顺序、§4.4 的报告结构、§9.2 的投票汇总区；发现不一致先改测试再改实现。
- [ ] **步骤 3：提交**：若步骤 1-2 有修正，提交信息 `test: 完成报告与导出验收`；无修正则跳过。
