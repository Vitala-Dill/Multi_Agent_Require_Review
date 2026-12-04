# 数据层

## 职责

`src/database.py` 使用标准库 `sqlite3` 实现评审会的数据持久化，不引入 ORM。它负责：

- 创建三张业务表并兼容旧库；
- 管理会话状态机（`pending → running → done | failed`）；
- 原子抢占评审、失败清理与结果事务化写入；
- 提供会话、文档、发言与 4 张模拟票的查询接口。

## 连接与时间

- 所有访问通过 `get_conn()` 上下文管理器完成：启用 `row_factory`、执行 `PRAGMA foreign_keys = ON`，正常退出时提交，最后关闭连接。
- 数据库路径由 `_db_path()` 在每次调用时读取 `DB_PATH` 环境变量，默认 `review.db`；测试可逐个用例切换临时库。
- `now()` 生成 UTC ISO-8601 秒级时间，统一用于 `create_time`。

## 表结构

| 表 | 说明 | 关键约束 |
| --- | --- | --- |
| `review_session` | 会话与需求正文内联，含 `status`、`verdict`、`final_report`、`rounds` | 主键 `id`；`status` 默认 `pending` |
| `agent_message` | 各轮评审发言 | `(session_id, round, agent)` 唯一；删除会话级联 |
| `review_vote` | 一次评审 4 张模拟专家票 | `(session_id, agent)` 唯一；删除会话级联 |

索引：

- `idx_review_session_create_time`、`idx_review_session_status`；
- `idx_agent_message_session`、`uq_agent_message_round`；
- `idx_review_vote_session`、`uq_review_vote_agent`。

## 迁移

`init_db()` 使用 `CREATE TABLE IF NOT EXISTS` 建表，并通过 `PRAGMA table_info(review_session)` 检测缺失列，只执行 `ALTER TABLE ... ADD COLUMN`：

- `verdict TEXT`
- `final_report TEXT`
- `rounds INTEGER NOT NULL DEFAULT 2`

迁移不重建表、不删除数据，可重复执行；旧 `sessions` / `documents` / `messages` 结构不在自动迁移范围内。

## 函数清单

### 会话与状态

| 函数 | 作用 |
| --- | --- |
| `create_session(session_id, title, file_name, content, rounds=2)` | 创建 `pending` 会话 |
| `get_session(session_id)` | 读取会话，含 `verdict`、`final_report`、`rounds`，时间别名为 `created_at` |
| `list_sessions()` | 按 `create_time DESC` 返回会话列表 |
| `claim_session(session_id, rounds)` | 单条条件 UPDATE 将 `pending` / `failed` 抢占为 `running`，同时清空旧报告、结论、发言与票数；受影响行数为 0 表示不可启动 |
| `mark_session_failed(session_id)` | 置为 `failed` 并清空报告与结论 |
| `finish_session(session_id, final_report, verdict)` | 置为 `done` 并写入报告与结论（供旧流程使用） |

### 文档与发言

| 函数 | 作用 |
| --- | --- |
| `get_document(session_id)` | 返回 `content`、`file_name`、`created_at` |
| `save_message(...)` / `get_messages(session_id)` | 写入 / 读取发言，读取按自增 `id` 顺序 |
| `save_votes(session_id, votes)` / `get_votes(session_id)` | 写入 / 读取 4 张票；读取按 `product → architect → tester → ux` 固定顺序 |

### 结果写入与清理

| 函数 | 作用 |
| --- | --- |
| `save_review_result(session_id, result)` | 在单个连接/事务内替换发言与票数、更新会话为 `done`；票数不是 4 张、角色重复或缺失时抛 `ValueError` 并整体回滚 |
| `clear_session_results(session_id)` | 先删票数再删发言，保留会话与文档 |

`result` 契约：

```python
{
    "messages": [{"round", "agent", "agent_name", "content"}],
    "votes": [{"agent", "agent_name", "vote", "reason"}],
    "report": "...",
    "verdict": "通过 | 有条件通过 | 不通过",
}
```

## 状态机

```text
pending ──启动──▶ running ──成功──▶ done
                     │
                     └──失败──▶ failed ──重试──▶ running
```

- 仅 `pending` / `failed` 可启动；`running` 与 `done` 重复启动由接口层返回 409。
- 原子抢占使用单条条件 UPDATE，避免并发请求重复评审。
- 评审成功前不持有数据库连接；失败时清理半成品并标记 `failed`。

## 测试

对应测试位于 `tests/backend/`：

- `test_database_migrations.py`：新库、旧库迁移、幂等、约束与索引；
- `test_database_state.py`：并发抢占（两个线程同时抢占同一会话，仅一个成功）；
- `test_database_results.py`：票数往返、事务回滚、清理与旧会话；
- `test_harness_db.py`：`DB_PATH` 按调用解析与临时库隔离。

## 相关文档

- 需求：[PRD §7 数据设计](../../PROJECT_PRD_V1.md)
- 数据库设计：[数据库设计文档](../../design/db/数据库设计文档.md)
- 实施计划：[数据层-plan.md](../../design/plans/数据层-plan.md)
