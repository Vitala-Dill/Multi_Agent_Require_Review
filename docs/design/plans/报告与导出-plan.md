# 报告与导出 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码。

**目标**：新增 `reporting.py`，负责两件事：为评审主席生成“票数汇总”提示文本；把会话、各轮发言、议题、票数与最终报告组装成确定性的 Markdown 导出文件（含表决汇总表与投票矩阵）。

**架构**：报告内容由主席模型生成，但结论与票数由程序提供；导出文件完全由程序拼装，不再次调用模型。所有 Markdown 表格单元格做管道符与换行转义，避免议题或理由中的 `|` 破坏表格。

**技术栈**：Python 3.10+；仅使用标准库与 `agent.prompts` 中的角色展示名。

**需求基线**：`docs/PROJECT_PRD_V1.md` §4.4（主席报告结构）、§8.4（导出顺序）、§9.2 第 6 项（投票矩阵）、§7.3（旧会话）、AC-13。

**前置计划**：数据层（数据契约）、提示词模板（角色展示名）、计票规则（`issue_tally`）。
**后续计划**：智能体调度与评审流程、接口层。

## 全局约束

- 语言：导出内容、表头、占位说明一律中文。
- 枚举：严重程度 `blocking` / `important` / `general`；投票 `agree` / `conditional` / `oppose`；议题结果 `passed` / `conditional` / `rejected`；结论 `通过` / `有条件通过` / `不通过`。
- 角色展示名固定：产品经理、系统架构师、测试工程师、用户体验设计师、评审主席。
- 导出只读：`build_export_markdown` 不得写数据库、不得调用模型、不得修改入参。
- 安全：导出不得包含 `ANTHROPIC_API_KEY` 或任何环境变量值。
- 旧会话：无议题、无票数、无结论时仍需导出成功，并给出明确“无表决记录”说明。
- 测试：不得发起网络请求。
- 文档变更：先自审并向用户呈现复核结论，用户批准后才可 commit / push。

## 复核重点

1. **竖线与换行破坏表格**：议题描述或投票理由包含 `|`、换行时必须转义；由任务 1、2 的转义用例覆盖。
2. **主席票列缺失或错位**：只有 2:2 议题有主席票，矩阵必须显示“—”而不是空白或错列；由任务 2 的矩阵用例覆盖。
3. **导出章节顺序**：PRD 规定七段顺序，任何重排都会破坏验收；由任务 4 的顺序用例覆盖。
4. **旧会话导出**：旧会话没有报告或表决数据时不能抛异常；由任务 4 的旧会话用例覆盖。
5. **密钥泄漏**：导出内容不得包含服务端环境变量；由任务 4 的敏感信息用例覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `reporting.py`（新建） | 标签映射、表格/矩阵/详情格式化、主席票数文本、导出组装 |
| `tests/test_reporting.py`（新建） | 格式化、转义、矩阵、顺序、旧会话、敏感信息 |

## 任务 1：标签映射、单元格转义与议题汇总表

**文件**
- 新建：`reporting.py`
- 测试：`tests/test_reporting.py`

**接口**
- 消费：`agent.prompts.AGENTS` 的展示名；`agent.voting.issue_tally`。
- 产出：
  - 常量映射：`SEVERITY_LABELS`（blocking→阻断、important→重要、general→一般）、`VOTE_LABELS`（agree→同意、conditional→有条件同意、oppose→反对）、`RESULT_LABELS`（passed→通过、conditional→有条件通过、rejected→否决）。
  - `escape_cell(text: str) -> str`：把 `|` 转为 `\|`，把换行转为 `<br>`，去掉首尾空白；`None` 转为空字符串。
  - `format_issue_table(issues: list[dict], votes: list[dict]) -> str`：输出 Markdown 表，列为：序号、议题、严重程度、同意、有条件、反对、议题结果；按 `seq` 升序；票数用 `issue_tally` 计算（主席票不计入三列）。
- 约束：议题为空时返回一行说明“无表决记录”，而不是空字符串；表头与分隔行必须成对出现。

- [ ] **步骤 1：编写失败测试**：
  - `test_escape_cell_pipe_and_newline`：输入 `a|b\nc`，断言输出为 `a\|b<br>c`。
  - `test_escape_cell_none_is_empty`：`None` 返回空字符串。
  - `test_issue_table_header_and_rows`：两个议题、8 张票，断言表头七列存在、行数等于议题数、票数正确。
  - `test_issue_table_uses_chinese_labels`：断言出现“阻断”“同意”“有条件通过”“否决”等中文标签。
  - `test_issue_table_counts_tiebreak_out`：2:2 + 主席票的议题，三列仍为 2/0/2，主席票不额外计入。
  - `test_issue_table_empty_returns_note`：空议题返回“无表决记录”。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 3：实现**：定义映射与转义；按议题聚合票数并拼装表格；表头使用中文。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 新增导出表格格式化与单元格转义`。

## 任务 2：投票矩阵与议题详情

**文件**
- 修改：`reporting.py`
- 测试：`tests/test_reporting.py`

**接口**
- 消费：任务 1 的标签与转义；`AGENTS` 展示名。
- 产出：
  - `format_vote_matrix(issues: list[dict], votes: list[dict]) -> str`：Markdown 表，列为：议题、产品经理、系统架构师、测试工程师、用户体验设计师、主席裁决；单元格为投票中文标签；该角色未投票显示“—”；主席裁决列只有 `is_tiebreak=True` 的票才显示，否则“—”；议题为空时返回“无表决记录”。
  - `format_issue_details(issues: list[dict], votes: list[dict]) -> str`：每个议题一个小节，包含问题描述、建议处理方案、提出者（展示名）、议题结果、主席归纳；随后按固定角色顺序列出四张评审票的“角色：投票标签——理由”，再列主席票（若有）；议题为空时返回“无表决记录”。
- 约束：角色列顺序固定为 `product`、`architect`、`tester`、`ux`，主席单独一列；理由必须转义；同一议题同一角色出现多张普通票属于非法数据，函数应抛 `ValueError`。

- [ ] **步骤 1：编写失败测试**：
  - `test_matrix_has_reviewer_and_chair_columns`：断言表头包含四位评审展示名与“主席裁决”。
  - `test_matrix_cells_use_chinese_labels`：断言同意/有条件同意/反对标签出现。
  - `test_matrix_missing_vote_is_dash`：某角色未投票时单元格为“—”。
  - `test_matrix_chair_only_for_two_two`：一个 2:2 议题含主席票，主席列为“同意（主席）”；一个非平票议题主席列为“—”。
  - `test_details_include_reasons_and_source_agents`：断言每个理由原文与提出者展示名出现。
  - `test_details_order_is_fixed`：断言四位评审的出现顺序为产品经理、系统架构师、测试工程师、用户体验设计师。
  - `test_duplicate_reviewer_vote_raises`：同一议题同一角色两张普通票抛 `ValueError`。
  - `test_empty_issues_returns_note`：两项函数均返回“无表决记录”。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 3：实现**：先按 `issue_seq` 分组，再按角色索引；矩阵与详情共用同一分组结果；主席票通过 `is_tiebreak` 识别。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 新增投票矩阵与议题详情导出`。

## 任务 3：主席票数汇总文本

**文件**
- 修改：`reporting.py`
- 测试：`tests/test_reporting.py`

**接口**
- 消费：任务 1 的标签；`issue_tally`。
- 产出：`build_tally_text(issues: list[dict], votes: list[dict], verdict: str) -> str`：供“最终报告”Prompt 使用的纯文本，包含：
  - 第一行固定结论：`程序计票结论：<verdict>`；
  - 每个议题一行：`#seq [严重程度] 标题 => 结果（同意 x / 有条件 y / 反对 z）`；
  - 每个议题下的每张票一行：`角色：投票标签——理由`；
  - 主席票追加“（主席裁决）”；
  - 主席归纳非空时追加一行：`主席归纳：...`。
- 约束：文本中不得出现“请重新计算”等引导模型改票的表述；结论由调用方传入并原样写入首行，函数不重新推导（议题的 `result` 已由计票规则计算完成）。

- [ ] **步骤 1：编写失败测试**：
  - `test_tally_text_contains_verdict_line`：传入 `verdict="有条件通过"`，断言首行包含“程序计票结论”与该结论。
  - `test_tally_text_contains_issue_result_and_counts`：断言议题标题、结果中文标签、三列票数出现。
  - `test_tally_text_lists_every_vote_reason`：断言四张评审票理由全部出现。
  - `test_tally_text_marks_chair_vote`：2:2 议题的主席理由带“主席裁决”标记。
  - `test_tally_text_includes_chair_note`：`chair_note` 非空时出现。
  - `test_tally_text_does_not_ask_model_to_recount`：断言不含“重新计算”“自行计票”等字样。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 3：实现**：按议题顺序拼装；复用任务 2 的分组逻辑；结论行使用调用方传入的 `verdict` 参数，函数不重新推导。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 新增主席报告票数汇总文本`。

## 任务 4：完整 Markdown 导出

**文件**
- 修改：`reporting.py`
- 测试：`tests/test_reporting.py`

**接口**
- 消费：任务 1-3 的全部格式化函数；会话、消息、议题、票数。
- 产出：`build_export_markdown(session: dict, messages: list[dict], issues: list[dict], votes: list[dict]) -> str`，严格按以下顺序输出：
  1. `# 需求评审报告：<title>` 与会议信息（会话 ID、源文件、创建时间、结论、参与角色、评审轮数=消息最大 round）；
  2. 总体结论；
  3. 表决汇总表（`format_issue_table`）；
  4. 议题详情与投票理由（`format_issue_details`）；
  5. 各轮完整发言（按 round 升序、同轮按消息顺序，标题含轮次与角色名）；
  6. 最终报告（`session["final_report"]` 原文）；
  7. 待确认事项与下一步行动：说明“详见最终报告的对应章节；如需调整，请重新上传修订版文档发起评审”。
- 约束：
  - 结论取 `session["verdict"]`，为空时显示“未生成（旧会话）”。
  - 旧会话 `final_report` 为空时，第 6 段显示“未生成评审报告”。
  - 导出不重新调用模型，不修改任何入参。
  - 文件名由接口层负责，本函数只返回内容。

- [ ] **步骤 1：编写失败测试**：
  - `test_export_section_order`：断言七个章节标题按顺序出现（用标题位置索引比较）。
  - `test_export_meeting_info_fields`：断言标题、会话 ID、文件名、创建时间、结论、五个角色名、轮数出现。
  - `test_export_includes_issue_table_and_matrix`：断言汇总表表头与投票矩阵表头都出现。
  - `test_export_includes_all_messages`：断言每条消息内容与“第 N 轮 · 角色名”标题出现。
  - `test_export_includes_final_report_verbatim`：断言报告原文完整出现。
  - `test_export_legacy_session`：`verdict` 与 `final_report` 为 None、议题票数为空，断言导出成功且含“未生成（旧会话）”“无表决记录”“未生成评审报告”。
  - `test_export_does_not_contain_env_secrets`：临时设置 `ANTHROPIC_API_KEY=secret-test-value`，断言导出内容不含该值。
  - `test_export_does_not_mutate_inputs`：深拷贝前后比较一致。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 3：实现**：按顺序拼装章节；复用任务 1-3；轮数与角色名从消息与 `AGENTS` 获取；旧会话分支加说明。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现完整 Markdown 评审报告导出`。

## 任务 5：导出验收与接口契约确认

**文件**
- 不新增文件；必要时修正前四个任务。

**接口**
- 消费：任务 1-4 的全部函数。
- 产出：接口层可直接调用的稳定导出契约。

- [ ] **步骤 1：全量运行**：`python -m pytest tests/test_reporting.py -q`。
- [ ] **步骤 2：与 PRD 对照**：逐条核对 §8.4 的七段顺序、§4.4 的七个报告部分、§9.2 的矩阵列；发现不一致先改测试再改实现。
- [ ] **步骤 3：提交**：若步骤 1-2 有修正，提交信息 `test: 完成报告与导出验收`；无修正则跳过。
