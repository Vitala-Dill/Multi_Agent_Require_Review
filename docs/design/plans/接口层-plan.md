# 接口层 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码。

**目标**：把上传校验、会话状态机、评审启动、会话列表/详情与 Markdown 导出完整落到 `api/routes.py`，满足 PRD §5、§8 的功能、错误码与并发要求。

**架构**：路由层负责校验、状态抢占、调用调度层、事务化持久化与错误映射。评审请求保持同步执行；启动前用原子条件更新抢占 `running`，失败时清理半成品并标记 `failed`，成功后一次性写入全部结果。

**技术栈**：FastAPI、Pydantic、现有 `database` / `agent.agent_service` / `reporting`。

**需求基线**：`docs/PROJECT_PRD_V1.md` §5（功能需求 FR-01 至 FR-13）、§5.1（上传与评审限制）、§8（接口）、§6.2（可靠性）、AC-01 至 AC-21。

**前置计划**：测试基础设施、数据层、报告与导出、智能体调度与评审流程。
**后续计划**：前端会议可视化、文档与配置同步。

## 全局约束

- 语言：所有 `detail` 错误信息中文。
- 上传限制：`.md` / `.markdown` / `.txt`；≤2MB；UTF-8；非空；正文 ≤`MAX_DOC_CHARS`（默认 30000）。
- 状态：`pending` / `running` / `done` / `failed`；仅 `pending` / `failed` 可启动；`running` 与 `done` 返回 409。
- `rounds` 取值 1-3，默认 2。
- 错误码：400（参数/文件/字符超限）、404（会话不存在）、409（重复启动）、502（模型/输出/保存失败）；所有错误使用中文 `detail`。
- 安全：`ANTHROPIC_API_KEY` 不得出现在响应、日志或导出；文件名只保留 basename。
- 数据：所有访问通过 `database` 函数；模型调用期间不持有连接。
- 测试：使用 `fake_agent`，不得发起真实网络请求；所有测试使用临时数据库。
- 文档变更：先自审并向用户呈现复核结论，用户批准后才可 commit / push。

## 复核重点

1. **并发重复启动**：两个请求同时抢同一 `pending` 会话，只能一个进入评审；由任务 2 的并发/409 用例覆盖。
2. **失败后半成品残留**：模型或持久化失败时必须清理消息、议题、票数；由任务 2 的失败与重试用例覆盖。
3. **字符上限边界**：30000 字符必须通过、30001 必须拒绝，且按字符而不是字节计算；由任务 1 的边界用例覆盖。
4. **旧会话详情**：没有议题与票数的旧会话，详情接口必须返回空列表而不是 500；由任务 3 的旧会话用例覆盖。
5. **错误泄漏**：502 的 `detail` 不得包含 API Key、堆栈或内部路径；由任务 4 的敏感信息用例覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `api/routes.py`（修改） | 上传、启动评审、列表、详情、导出、错误映射 |
| `main.py`（修改） | 注册 `RequestValidationError` 处理器，统一参数错误为 400 |
| `tests/test_api_upload.py`（新建） | 上传校验与字符上限 |
| `tests/test_api_review.py`（新建） | 状态机、成功/失败、重试、并发 |
| `tests/test_api_sessions.py`（新建） | 列表、详情、旧会话、导出 |

## 任务 1：上传校验与字符上限

**文件**
- 修改：`api/routes.py`
- 测试：`tests/test_api_upload.py`

**接口**
- 消费：`database.create_session`、`save_document`；`client` fixture。
- 产出：
  - `max_doc_chars() -> int`：每次读取 `MAX_DOC_CHARS`，默认 30000；非整数或小于等于 0 时回退 30000。
  - 上传校验顺序：basename → 后缀 → 读取字节 → 2MB → UTF-8 解码 → 去空白非空 → 字符数上限。
  - 合法上传返回 `{session_id, title, file_name, status: "pending"}`；标题取文件名去扩展名。
  - 失败不创建会话与文档。
- 错误信息（建议固定）：
  - 类型：`仅支持 .md / .markdown / .txt 文件`
  - 大小：`文件不能超过 2MB`
  - 编码：`文件需使用 UTF-8 编码`
  - 空文件：`文件内容为空`
  - 字符超限：`文档正文超过 30000 字符上限，请拆分后重试`（数字取实际配置值）
- 约束：不得改变现有成功响应的字段名；文件名路径穿越必须被 basename 消除。

- [ ] **步骤 1：编写失败测试** `tests/test_api_upload.py`：
  - `test_upload_valid_markdown_creates_pending_session`：上传 `.md`，断言 200、`status="pending"`、返回 `session_id`，数据库存在会话与文档，标题正确。
  - `test_upload_accepts_markdown_and_txt`：`.markdown`、`.txt` 均成功。
  - `test_upload_rejects_pdf`：`.pdf` 返回 400，`detail` 含允许类型，且数据库无会话。
  - `test_upload_rejects_oversize`：内容超过 2MB 返回 400。
  - `test_upload_rejects_non_utf8`：非法 UTF-8 字节返回 400。
  - `test_upload_rejects_empty`：仅空白字符返回 400。
  - `test_upload_rejects_over_char_limit`：30001 个字符返回 400，且无会话创建。
  - `test_upload_accepts_exactly_limit`：30000 个字符成功。
  - `test_upload_uses_configured_char_limit`：设置 `MAX_DOC_CHARS=100`，101 字符被拒绝，信息包含 100。
  - `test_upload_strips_path_components`：文件名 `../../evil.md` 保存的 `file_name` 为 `evil.md`。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_api_upload.py -q`。
- [ ] **步骤 3：实现**：增加 `max_doc_chars()`；在现有上传逻辑中加入字符数校验；确保所有失败分支在创建会话前返回。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_api_upload.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 增加文档正文字符上限与上传校验`。

## 任务 2：启动评审、状态机与失败清理

**文件**
- 修改：`api/routes.py`
- 修改：`main.py`（注册 `RequestValidationError` 处理器）
- 测试：`tests/test_api_review.py`

**接口**
- 消费：`database.get_session`、`get_document`、`claim_session`、`mark_session_failed`、`save_review_result`、`clear_session_results`；`agent.agent_service.run_review` 与 `AgentOutputError`。
- 产出：
  - `POST /api/review/{session_id}`：
    1. 会话不存在 → 404 `会话不存在`；
    2. 缺少文档 → 400 `会话缺少需求文档`；
    3. `claim_session` 失败 → 重新读取状态；`running` → 409 `该会话正在评审中`；`done` → 409 `该会话已完成评审，请重新上传文档`；其他 → 409 `该会话当前不可启动评审`；
    4. 抢占成功后调用 `run_review(document, rounds)`；
    5. 成功：`save_review_result` 写入全部结果并置 `done`；
    6. 任一失败：`clear_session_results` 后 `mark_session_failed`，返回 502；
    7. 成功响应：`{session_id, status: "done", verdict, messages, issues, report}`；每个议题内嵌 `votes` 列表。
  - 错误映射：
    - 请求体校验失败（Pydantic `RequestValidationError`，如 `rounds` 越界、JSON 结构错误）→ 400，detail 为中文参数错误说明；
    - `AgentOutputError` → 502，detail 使用异常信息；
    - `RuntimeError`（含缺少 API Key）→ 502，detail 使用异常信息；
    - `requests.RequestException` → 502 `模型调用失败，请检查网络或 API 配置后重试`；
    - 其他异常 → 502 `评审失败，请稍后重试`，不输出堆栈与内部细节。
  - 结果保存失败：清理并标记 `failed`，返回 502 `评审结果保存失败，请重试`。
- 约束：先抢占再调用模型；模型调用期间不持有数据库连接；失败清理与标记失败都不得掩盖原始 502。
- 响应分组契约：`issues` 每项在数据库字段基础上增加 `votes`，票按“产品经理、系统架构师、测试工程师、用户体验设计师、主席裁决”顺序排列。

- [ ] **步骤 1：编写失败测试** `tests/test_api_review.py`：
  - `test_start_review_success`：配置完整替身响应，断言 200、`status="done"`、含 `verdict`、`messages`、`issues`、`report`，每个议题 4 张票，数据库状态与结果一致。
  - `test_start_missing_session_returns_404`。
  - `test_start_missing_document_returns_400`：创建会话但不存文档。
  - `test_start_running_returns_409`：把状态改为 `running` 后调用。
  - `test_start_done_returns_409`：完成一次后再次调用。
  - `test_start_failed_can_retry`：先把状态置 `failed`，配置合法响应，断言 200 且结果完整。
  - `test_start_agent_output_error_marks_failed_and_cleans`：替身抛出 `AgentOutputError`，断言 502、状态 `failed`、消息/议题/票数均为空。
  - `test_start_network_error_maps_502`：替身抛 `requests.Timeout`，断言 502、状态 `failed`、detail 中文且不含堆栈。
  - `test_start_missing_api_key_maps_502`：替身抛出 `RuntimeError("未配置 ANTHROPIC_API_KEY，请在 .env 中填写后重试")`，断言 502、状态 `failed`、detail 包含“未配置 ANTHROPIC_API_KEY”。
  - `test_start_retry_after_failure_completes`：失败后再次启动，断言成功且无旧残留。
  - `test_start_concurrent_only_one_succeeds`：用 `monkeypatch` 把 `api.routes.run_review` 替换为“设置已进入事件 → 等待放行事件 → 返回最小合法结果”的阻塞函数；在线程中发起第一个启动请求，主线程等待“已进入事件”后再发起第二个请求，断言第二个立即返回 409；放行第一个请求并等待线程结束后断言其 200，数据库中只有一套消息/议题/票数。该用例同时验证 409 分支与“模型调用期间不持有数据库连接”。
  - `test_rounds_defaults_to_two`：不传 body 时消息轮数为 1、2。
  - `test_rounds_one_and_three`：分别传 1 与 3，断言轮数符合 PRD。
  - `test_rounds_out_of_range_returns_400`：`rounds=0` 与 `rounds=4` 返回 400，detail 中文。
  - `test_malformed_body_returns_400`：请求体不是合法 JSON 对象时返回 400。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_api_review.py -q`。
- [ ] **步骤 3：实现**：
  - 引入 `claim_session`、`save_review_result`、`clear_session_results`、`mark_session_failed`，删除旧的 check-then-set 与 `update_session_status` 调用，并从 `database.py` 删除已无引用的 `update_session_status`。
  - 注册 `RequestValidationError` 处理器（在 `main.py` 中），把请求体校验失败统一转为 400 中文 `detail`。
  - 实现异常映射与清理；分组议题票数。
  - 保持同步 endpoint。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_api_review.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现评审启动状态机与失败清理`。

## 任务 3：会话列表与详情

**文件**
- 修改：`api/routes.py`
- 测试：`tests/test_api_sessions.py`

**接口**
- 消费：`database.list_sessions`、`get_session`、`get_document`、`get_messages`、`get_issues`、`get_votes`。
- 产出：
  - `GET /api/sessions`：返回 `{sessions: [...]}`；每项含 `id`、`title`、`file_name`、`status`、`verdict`、`created_at`。
  - `GET /api/sessions/{session_id}`：404 规则不变；返回：
    - `session`：完整会话记录（含 `verdict`、`final_report`）；
    - `document`：文档正文或 None；
    - `messages`：各轮消息；
    - `issues`：按 `seq` 的议题，每项内嵌 `votes`（顺序同任务 2）。
- 约束：旧会话（无议题/票数）返回 `issues: []`；不得因为 `verdict` 为 None 报错。

- [ ] **步骤 1：编写失败测试**：
  - `test_list_sessions_includes_verdict`：完成一次评审后断言列表项含结论。
  - `test_detail_returns_full_meeting`：断言文档、消息、议题、票数、报告齐全。
  - `test_detail_groups_votes_under_issue`：断言每个议题的 `votes` 数量与角色正确，主席票只在平票议题出现。
  - `test_detail_missing_session_returns_404`。
  - `test_detail_legacy_session_returns_empty_issues`：只有会话与文档时 `issues=[]`、`verdict` 为 None。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_api_sessions.py -q`。
- [ ] **步骤 3：实现**：复用任务 2 的分组函数；列表查询字段已由数据层包含 `verdict`；详情组装四部分。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_api_sessions.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 扩展会话列表与详情返回议题票数`。

## 任务 4：Markdown 导出接口

**文件**
- 修改：`api/routes.py`
- 测试：`tests/test_api_sessions.py`

**接口**
- 消费：`reporting.build_export_markdown`；`database.get_session`、`get_messages`、`get_issues`、`get_votes`。
- 产出：
  - `GET /api/sessions/{session_id}/export`：
    - 会话不存在 → 404；
    - `final_report` 为空 → 400 `该会话尚未生成评审报告`；
    - 成功：`text/markdown; charset=utf-8`，文件名 `review_{session_id}.md`，正文为 `build_export_markdown` 结果。
- 约束：不得在路由中重复拼装导出内容；不得包含 API Key。

- [ ] **步骤 1：编写失败测试**：
  - `test_export_returns_markdown_with_filename`：断言 200、媒体类型、`Content-Disposition` 含 `review_<id>.md`。
  - `test_export_contains_sections`：断言七个章节标题按顺序出现。
  - `test_export_missing_session_returns_404`。
  - `test_export_without_report_returns_400`：`pending` 会话导出返回 400。
  - `test_export_does_not_leak_api_key`：设置环境变量后断言响应正文不含其值。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_api_sessions.py -q`。
- [ ] **步骤 3：实现**：路由改为调用 `build_export_markdown`；保留响应头设置；移除旧的内联拼装。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_api_sessions.py -q`。
- [ ] **步骤 5：提交**：提交信息 `refactor: 导出接口改用统一报告组装`。

## 任务 5：接口层全量验收

**文件**
- 不新增文件；必要时修正前四个任务。

**接口**
- 消费：任务 1-4 的全部产物。
- 产出：与 PRD 验收场景一一对应的接口行为。

- [ ] **步骤 1：全量运行**：`python -m pytest tests/test_api_upload.py tests/test_api_review.py tests/test_api_sessions.py -q`。
- [ ] **步骤 2：对照验收场景**：逐条核对 AC-01、AC-02、AC-11、AC-13、AC-15、AC-19、AC-20、AC-21 中属于接口层的部分；缺口补测试。
- [ ] **步骤 3：检查错误码**：用测试覆盖 400/404/409/502 四类，确认没有 500 泄漏堆栈。
- [ ] **步骤 4：提交**：若步骤 1-3 有修正，提交信息 `test: 完成接口层验收`；无修正则跳过。
