# 数据层 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码。

**目标**：把数据模型补全为评审会完整结构：`review_session.verdict` 与 `review_vote`（每次评审 4 张模拟专家票），并提供原子状态抢占、整场评审结果的事务化写入、失败清理与旧库兼容能力。本期不使用 `issues` 表，不保存逐议题投票。

**架构**：`database.py` 继续使用标准库 `sqlite3` 与 `get_conn()` 上下文管理器，不引入 ORM。写入分两类：状态类写入（单条 `UPDATE`）与结果类写入（一次事务内完成消息、票数与会话状态）；任何失败都整体回滚，不产生半成品。每场评审以恰好 4 条票为准，不建议题表。

**技术栈**：Python 3.10+、SQLite（标准库 `sqlite3`）。

**需求基线**：`docs/PROJECT_PRD_V1.md` §7（数据设计）、§6.2（可靠性）、§6.5（可维护性）、§8.3（会话详情字段）。

**前置计划**：测试基础设施。
**后续计划**：报告与导出、智能体调度与评审流程、接口层、文档与配置同步。

## 全局约束

- 语言：界面、Prompt、报告、错误提示、代码注释一律中文。
- 运行环境：Python 3.10+；SQLite 使用标准库 `sqlite3`，不引入 ORM。
- 依赖：不新增运行时依赖；测试依赖仅 `pytest` 与 `httpx`。
- 配置精确值：`DB_PATH` 默认 `review.db`；路径按调用读取环境变量（测试基础设施计划已实现）。
- 枚举：会话状态 `pending` / `running` / `done` / `failed`；结论与投票值 `通过` / `有条件通过` / `不通过`；角色 key `product` / `architect` / `tester` / `ux`。
- 票数：每次评审恰好 4 条，角色唯一且顺序固定。
- 数据访问：一律通过 `database.get_conn()`；模型调用期间不持有数据库连接。
- 时间：统一使用 `database.now()` 生成 UTC ISO 秒级时间。
- 安全：不得在数据库、日志或导出中保存 `ANTHROPIC_API_KEY`。
- 测试：全部使用临时数据库，不得发起真实网络请求。
- 文档变更：先自审并向用户呈现复核结论，用户批准后才可 commit / push。

## 复核重点

1. **迁移幂等与旧库兼容**：旧 `review.db` 没有 `verdict` 字段，重复启动不能报错、不能丢数据；由任务 1 的旧库与幂等用例覆盖。
2. **事务原子性**：结果写入中途失败时，消息、票数、会话状态必须全部保持原样；由任务 4 的注入失败用例覆盖。
3. **并发抢占**：两个请求同时启动同一 `pending` 会话，只能有一个成功；由任务 3 的多线程用例覆盖。
4. **票数唯一性**：同一会话同一角色只能有一条票；4 条票必须齐全；由任务 2、4 的约束用例覆盖。
5. **历史会话无投票数据**：旧会话查询详情时票数应为空列表而不是报错；由任务 4 的旧会话用例覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `database.py`（修改） | 表结构、迁移、会话状态、结果持久化、查询 |
| `tests/test_database_migrations.py`（新建） | 新库、旧库迁移、幂等 |
| `tests/test_database_state.py`（新建） | 状态抢占、完成/失败、列表字段 |
| `tests/test_database_results.py`（新建） | 票数往返、事务、清理、旧会话 |

## 任务 1：`review_session.verdict` 字段与旧库兼容

**文件**
- 修改：`database.py`（`init_db`）
- 测试：`tests/test_database_migrations.py`

**接口**
- 消费：`get_conn()`、现有 `review_session` 表。
- 产出：
  - 新建库的 `review_session` 表包含 `verdict TEXT`（允许 NULL）。
  - `init_db()` 对已存在但缺少 `verdict` 的 `review_session` 表执行一次 `ALTER TABLE ... ADD COLUMN verdict TEXT`。
  - 迁移可重复执行；已有行保留，`verdict` 为 NULL。
- 约束：不得重建表、不得删除数据；迁移检测通过 `PRAGMA table_info(review_session)` 完成。

- [ ] **步骤 1：编写失败测试**：
  - `test_fresh_database_has_verdict_column`：新建库后 `PRAGMA table_info(review_session)` 含 `verdict`。
  - `test_legacy_database_is_migrated`：手工创建不含 `verdict` 的旧 `review_session` 表并插入记录，调用 `init_db()` 后字段出现、原记录仍在。
  - `test_init_db_is_idempotent`：连续调用两次不报错。
  - `test_migration_does_not_touch_existing_verdict`：已有 `verdict='通过'` 的记录保持原值。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_database_migrations.py -q`。
- [ ] **步骤 3：实现**：建表加入 `verdict TEXT`；通过 `PRAGMA table_info` 检测后加列，不重建表。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_database_migrations.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 增加会话结论字段并支持旧库迁移`。

## 任务 2：`review_vote` 表、索引与唯一约束

**文件**
- 修改：`database.py`（`init_db`）
- 测试：`tests/test_database_migrations.py`

**接口**
- 产出：以下表与约束由 `init_db()` 创建（`IF NOT EXISTS`）：
  - `review_vote`：`id` 自增主键、`session_id`、`agent`、`agent_name`、`vote`、`vote_comment`、`create_time`。
  - 索引：`idx_review_vote_session(session_id)`。
  - 唯一约束：`review_vote(session_id, agent)`。
  - 外键：`review_vote.session_id → review_session.id`。
- 约束：`get_conn()` 每次连接执行 `PRAGMA foreign_keys = ON`；枚举值不在数据库层加 CHECK，统一由程序层校验；理由列名为 `vote_comment`，接口以 `reason` 返回。

- [ ] **步骤 1：编写失败测试**：
  - `test_review_vote_table_exists`：断言表存在且字段名与清单一致。
  - `test_review_vote_index_exists`：查询 `sqlite_master`，断言索引存在。
  - `test_vote_unique_per_session_agent`：同一会话同一角色插入两条票，第二次抛 `sqlite3.IntegrityError`；不同会话同一角色可插入。
  - `test_review_vote_foreign_key_is_enforced`：为不存在的会话插入票失败。
  - `test_init_db_idempotent_with_review_vote`：连续执行两次不报错。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_database_migrations.py -q`。
- [ ] **步骤 3：实现**：在 `init_db()` 中追加 `review_vote` 建表、索引与唯一约束；在 `get_conn()` 建立连接后执行 `PRAGMA foreign_keys = ON`。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_database_migrations.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 新增模拟投票数据表`。

## 任务 3：会话状态 DAO 与原子抢占

**文件**
- 修改：`database.py`
- 测试：`tests/test_database_state.py`

**接口**
- 消费：任务 1-2 的表结构。
- 产出：
  - `claim_session(session_id) -> bool`：单条条件更新把状态从 `pending` / `failed` 置为 `running`；受影响行数为 1 返回 True，否则 False。
  - `mark_session_done(session_id, verdict: str, final_report: str) -> None`：设置 `status='done'`、`verdict`、`final_report`。
  - `mark_session_failed(session_id) -> None`：设置 `status='failed'`，不改 `verdict` 与 `final_report`。
  - `get_session(session_id) -> dict | None`：返回值包含 `verdict`。
  - `list_sessions() -> list[dict]`：每项包含 `verdict`，按 `create_time DESC` 排序。
- 约束：`claim_session` 必须是单条 SQL，不得先查后写；`mark_session_done` 只允许在评审成功后调用。

- [ ] **步骤 1：编写失败测试**：
  - `test_claim_pending_succeeds_once`：第一次 True，第二次 False，状态为 `running`。
  - `test_claim_failed_session_succeeds`：`failed` 可再次抢占。
  - `test_claim_running_and_done_fail`：`running` 与 `done` 均 False。
  - `test_claim_missing_session_returns_false`：不存在返回 False。
  - `test_concurrent_claim_only_one_wins`：两个线程用 `Barrier` 同时抢占，恰好一个 True、一个 False。
  - `test_mark_done_sets_verdict_and_report`：状态、结论、报告同时写入。
  - `test_mark_failed_keeps_previous_verdict_untouched`：先写 `verdict`，再标记失败，结论不变。
  - `test_list_and_get_include_verdict`：列表与详情都包含 `verdict`。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_database_state.py -q`。
- [ ] **步骤 3：实现**：按接口新增函数；`list_sessions` 查询字段加入 `verdict`。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_database_state.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现会话原子抢占与完成/失败状态写入`。

## 任务 4：结果持久化、清理与查询

**文件**
- 修改：`database.py`
- 测试：`tests/test_database_results.py`

**接口**
- 消费：任务 1-3 的表结构与状态函数。
- 产出：
  - `save_review_result(session_id: str, result: dict) -> None`：在**一个事务**内完成：
    1. 删除该会话已有 `review_vote`、`agent_message`；
    2. 写入 `result["messages"]`；
    3. 写入 `result["votes"]`（4 条，理由写入 `vote_comment`）；
    4. 更新会话为 `done`，写入 `verdict` 与 `report`。
    任一环节失败整体回滚，会话状态保持调用前的值。
  - `clear_session_results(session_id: str) -> None`：删除消息与票数，保留会话与文档；删除顺序必须为票数 → 消息。
  - `get_messages(session_id) -> list[dict]`：保持现有字段与顺序。
  - `get_votes(session_id) -> list[dict]`：按固定角色顺序返回；字段含 `agent`、`agent_name`、`vote`、`reason`（由 `vote_comment` 别名返回）。
  - `result` 字典契约：`messages`、`votes`、`report`、`verdict`；消息字段为 `round`、`agent`、`agent_name`、`content`；票数字段为 `agent`、`agent_name`、`vote`、`reason`。
- 约束：`save_review_result` 不得调用逐条提交函数；必须共享同一连接以保证事务性。票数不是 4 条、角色重复或缺失时抛 `ValueError` 并回滚。

- [ ] **步骤 1：编写失败测试**：
  - `test_save_review_result_roundtrip`：构造 1 条消息、4 张票，保存后断言消息、票数顺序与字段；会话状态 `done`，结论与报告已写入。
  - `test_save_review_result_replaces_old_results`：同一会话保存两次不同结果，第二次完全覆盖。
  - `test_save_review_result_rolls_back_on_wrong_vote_count`：3 张票，断言抛 `ValueError`，消息/票数为空，会话状态保持 `running`。
  - `test_save_review_result_rolls_back_on_duplicate_agent`：重复 `product` 抛错并回滚。
  - `test_clear_session_results_keeps_session_and_document`：清理后消息与票数为空，会话与文档仍在。
  - `test_get_votes_orders_by_fixed_role_order`：乱序写入后读出仍按 product/architect/tester/ux。
  - `test_legacy_session_has_empty_results`：只有会话与文档时 `get_votes` 返回空列表，`get_session` 的 `verdict` 为 None。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_database_results.py -q`。
- [ ] **步骤 3：实现**：按接口实现五个函数；`save_review_result` 内部先校验票数，再执行插入；所有操作使用同一个 `get_conn()` 上下文。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_database_results.py -q`。
- [ ] **步骤 5：提交**：提交信息 `feat: 实现评审结果事务化写入与查询`。

## 任务 5：数据层回归与旧库验收

**文件**
- 不新增文件；必要时修正前四个任务。

**接口**
- 消费：任务 1-4 的全部产物。
- 产出：可被接口层直接依赖的稳定数据 API。

- [ ] **步骤 1：全量运行**：`python -m pytest tests/test_database_migrations.py tests/test_database_state.py tests/test_database_results.py -q`。
- [ ] **步骤 2：旧库演练**：复制一份当前 `review_*` 结构的数据库到临时目录，设置 `DB_PATH` 指向它，重复执行 `init_db()`，再依次创建会话、读取文档、保存完整结果，断言全部成功且原有数据不丢失。
- [ ] **步骤 3：检查 SQLite 设置**：断言连接时 `PRAGMA foreign_keys` 返回 1。
- [ ] **步骤 4：提交**：若步骤 1-3 有修正，提交信息 `test: 完成数据层旧库与约束回归`；无修正则跳过。
