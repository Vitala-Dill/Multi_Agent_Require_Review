# 测试基础设施

## 目录划分

```text
tests/
├── conftest.py             共享 fixture：临时库、模型替身、网络守卫、TestClient
├── fakes.py                FakeAgent 可编程模型替身
├── backend/                后端单元与接口测试
│   ├── 单元测试报告.md      最近一次后端测试报告
│   └── test_*.py
└── frontend/               前端静态资源冒烟测试
    └── test_frontend_static.py
```

## 测试命令

```bash
# 全量测试
python -m pytest

# 仅后端
python -m pytest tests/backend

# 仅前端静态测试
python -m pytest tests/frontend

# 真实模型端到端（默认跳过，会产生真实费用）
RUN_REAL_E2E=1 python -m pytest tests/backend/test_e2e_deepseek.py -q
```

`pytest.ini` 设置 `testpaths = tests`、`addopts = -q`，并注册 `allow_network` 标记。

## 共享 fixture

### `isolated_db_path`（自动启用）

每个用例创建独立的临时数据库路径并设置 `DB_PATH`，用例结束后恢复环境变量，避免污染仓库根目录的 `review.db`。

### `db`

在 `isolated_db_path` 基础上调用 `init_db()`，返回临时库路径。

### `fake_agent`

把 `src.agent.agent_service.call_agent` 替换为 `FakeAgent`，用例结束后自动还原并清空调用记录。

### `no_network`（自动启用）

默认把 `requests.post` 替换为立即抛出 `AssertionError("测试中禁止真实网络请求")` 的函数；带 `@pytest.mark.allow_network` 的用例例外。

### `client`

以上下文管理器方式启动 `TestClient(src.main.app)`，触发 FastAPI lifespan（含 `init_db()`）。

## FakeAgent

`tests/fakes.py` 提供与 `call_agent(agent_key, stage, user_prompt)` 签名一致的替身：

- `queue(stage, agent_key, *responses)`：为指定阶段与角色排队响应；
- `set_default(stage, response)`：设置阶段兜底响应；
- `calls`：按顺序记录 `(agent_key, stage, user_prompt)`；
- 响应可以是字符串、异常实例或无参可调用对象；
- 内部使用锁保护队列，可在多线程测试中复用；
- 未配置响应时抛出带阶段与角色信息的 `AssertionError`。

阶段名固定为 `round1`、`round2`、`report`、`report_retry`。

## 测试分层

| 目录 / 文件 | 覆盖范围 |
| --- | --- |
| `test_harness_db.py`、`test_harness_client.py`、`test_fake_agent.py` | 测试基座本身 |
| `test_database_migrations.py`、`test_database_state.py`、`test_database_results.py` | 数据层 |
| `test_prompts.py` | 提示词模板 |
| `test_voting.py` | 计票规则与 81 种组合 |
| `test_reporting.py` | 报告与导出 |
| `test_orchestration_rounds.py`、`test_orchestration_report.py`、`test_orchestration_flow.py` | 智能体调度与总流程 |
| `test_model_calls.py` | 请求头、thinking、token 日志、预算 |
| `test_api_upload.py`、`test_api_review.py`、`test_api_sessions.py` | 接口层 |
| `test_persistence.py` | 重启持久化与失败清理 |
| `test_e2e_deepseek.py` | 真实模型端到端，默认跳过 |
| `tests/frontend/test_frontend_static.py` | 页面、静态资源、XSS 静态检查 |

## 测试报告

最近一次后端测试报告位于 [`tests/backend/单元测试报告.md`](../../../tests/backend/单元测试报告.md)，包含执行时间、环境、用例统计、分层结果与已知限制。

## 相关文档

- 需求：[PRD §10 测试与验收](../../PROJECT_PRD_V1.md)
- 实施计划：[测试基础设施-plan.md](../../design/plans/测试基础设施-plan.md)
