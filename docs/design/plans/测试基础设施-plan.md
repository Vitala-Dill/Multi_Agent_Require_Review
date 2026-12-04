# 测试基础设施 实施计划

> **供执行智能体使用**：按任务顺序执行。每个任务内先写测试、再跑失败、再实现、再跑通过、最后提交。本计划书只描述“做什么”和“验收标准”，不包含实现代码；实现细节由执行者按接口约定完成。

**目标**：建立 pytest 测试基座（临时数据库、可编程的模型替身、FastAPI 测试客户端、网络隔离），让后续所有模块都能以 TDD 方式独立开发和验收。

**架构**：测试完全在进程内运行。数据库通过 `DB_PATH` 环境变量指向每个用例独立的临时文件；模型调用通过替换 `agent.agent_service.call_agent` 为可编程替身来拦截；HTTP 层使用 FastAPI `TestClient`；默认禁止任何真实网络请求。

**技术栈**：Python 3.10+、pytest、httpx（`TestClient` 依赖）、标准库 `sqlite3`、FastAPI。

**需求基线**：`docs/PROJECT_PRD_V1.md` §10（测试与验收）、§6.2（可靠性）、§6.5（可维护性）；`CLAUDE.md` 工作流约定。

**前置计划**：无。
**后续计划**：数据层、提示词模板、计票规则、报告与导出、智能体调度与评审流程、接口层、前端会议可视化、文档与配置同步。

## 全局约束

- 语言：界面、Prompt、报告、错误提示、代码注释一律中文。
- 运行环境：Python 3.10+；SQLite 使用标准库 `sqlite3`，不引入 ORM。
- 依赖：不新增运行时依赖；测试依赖仅 `pytest` 与 `httpx`，写入 `requirements-dev.txt`。
- 配置精确值：`CLAUDE_MODEL` 默认 `claude-opus-5-5`（当前部署 `deepseek-flash`）；`CLAUDE_MAX_TOKENS` 默认 `4096`（当前部署 `8192`）；`CLAUDE_TIMEOUT` 默认 `180`；`REVIEW_TIMEOUT` 默认 `900`；`MODEL_THINKING` 默认 `disabled`；`MAX_MODEL_CALLS` 默认 `10`；`LOG_LEVEL` 默认 `INFO`；`MAX_DOC_CHARS` 默认 `30000`；`DB_PATH` 默认 `review.db`。
- 上传限制：`.md` / `.markdown` / `.txt`；≤2MB；UTF-8；非空；正文 ≤30000 字符。
- 评审角色 key：`product`、`architect`、`tester`、`ux`；主席 `moderator`；展示名固定为产品经理、系统架构师、测试工程师、用户体验设计师、评审主席。
- 枚举：会话状态 `pending` / `running` / `done` / `failed`；投票与结论 `通过` / `有条件通过` / `不通过`。
- 票务规则：每次评审恰好 4 张模拟专家票，角色为 `product` / `architect` / `tester` / `ux`；结论由程序按固定规则计算。
- 调用规模：`rounds=1` 为 5 次；`rounds=2` 为 9 次；报告校验失败重试上限 1 次；`MAX_MODEL_CALLS` 默认 10 为硬上限；`REVIEW_TIMEOUT` 默认 900 秒为总时长硬上限；网络错误不重试。
- 安全：`ANTHROPIC_API_KEY` 仅存服务端 `.env`，不得出现在前端、日志、响应或导出中。
- 数据访问：一律通过 `database.get_conn()`；模型调用期间不持有数据库连接。
- 测试：单元与接口测试不得发起真实网络请求；所有测试使用临时数据库，不得写入仓库根目录的 `review.db`。
- 文档变更：先自审并向用户呈现复核结论，用户明确批准后才可 commit / push。

## 复核重点

1. **环境变量泄漏**：测试结束后 `DB_PATH` 必须恢复原值，避免后续测试或开发者本地运行写入错误的数据库文件；由任务 2 的隔离用例覆盖。
2. **替身竞态**：接口层并发测试可能在多线程中复用替身，替身必须线程安全；由任务 3 的多线程用例覆盖。
3. **真实网络逃逸**：任何测试都不应意外调用 Claude API 或消耗额度；由任务 4 的全局网络守卫覆盖。
4. **临时库路径含中文或空格**：Windows 下路径常见中文目录，数据库连接必须仍然可用；由任务 2 的 Unicode 路径用例覆盖。
5. **测试间状态污染**：上一个用例写入的消息、票数不得影响下一个用例；由任务 2 的自动隔离 fixture 与任务 3 的替身重置覆盖。

## 文件结构

| 文件 | 责任 |
| --- | --- |
| `requirements-dev.txt` | 仅测试依赖：`pytest`、`httpx` |
| `pytest.ini` | 指定 `testpaths=tests` 与安静输出 |
| `tests/conftest.py` | 自动临时库、`db`、`client`、`fake_agent`、网络守卫 fixture |
| `tests/fakes.py` | 可编程的 `FakeAgent`，按“阶段 + 角色”排队返回响应 |
| `tests/test_harness_db.py` | 数据库路径与隔离测试 |
| `tests/test_fake_agent.py` | 替身行为与线程安全测试 |
| `tests/test_harness_client.py` | TestClient 与网络守卫测试 |
| `database.py`（修改） | 数据库路径改为按调用读取环境变量 |

## 任务 1：测试依赖与 pytest 配置

**文件**
- 新建：`requirements-dev.txt`
- 新建：`pytest.ini`

**接口**
- 消费：无。
- 产出：`python -m pytest` 可在项目根目录运行；测试目录固定为 `tests/`。

- [ ] **步骤 1：创建测试依赖清单**：`requirements-dev.txt` 仅包含 `pytest` 与 `httpx` 两行，不固定版本，沿用现有 `requirements.txt` 的风格。
- [ ] **步骤 2：创建 pytest 配置**：`pytest.ini` 设置 `testpaths = tests`、`addopts = -q`；不启用异步插件，本期测试全部同步。
- [ ] **步骤 3：安装并验证**：运行 `pip install -r requirements-dev.txt`，随后运行 `python -m pytest`；预期提示未收集到测试（退出码 5），说明配置生效且当前无测试。
- [ ] **步骤 4：提交**：提交信息 `test: 添加 pytest 测试基座配置`。

## 任务 2：数据库路径按调用解析与自动临时库

**文件**
- 修改：`database.py`（把模块级 `DB_PATH` 常量改为函数 `_db_path()`，`get_conn()` 与 `init_db()` 每次调用时读取 `DB_PATH` 环境变量；默认 `review.db`）
- 新建：`tests/conftest.py`
- 新建：`tests/test_harness_db.py`

**接口**
- 消费：现有 `init_db()`、`get_conn()`、`now()`。
- 产出：
  - `_db_path() -> str`：每次调用读取 `os.getenv("DB_PATH", "review.db")`。
  - fixture `isolated_db_path`（自动启用）：为每个用例创建独立临时路径并设置 `DB_PATH`，用例结束后恢复。
  - fixture `db`：在 `isolated_db_path` 基础上调用 `init_db()`，返回临时库路径。
- 约束：不得在 `database.py` 顶层缓存路径；不得改变 `get_conn()` 的提交/关闭语义。

- [ ] **步骤 1：编写失败测试** `tests/test_harness_db.py`：
  - `test_db_path_reads_env_each_call`：设置 `DB_PATH` 为临时路径 A，通过 `get_conn` 写入一条 `review_session` 记录；再把 `DB_PATH` 改为临时路径 B，通过 `get_conn` 查询，断言 B 中查不到该记录，且 A、B 两个文件都存在。
  - `test_isolated_db_path_is_autouse`：断言当前 `DB_PATH` 位于 pytest 临时目录下，且不等于项目根目录的 `review.db`。
  - `test_db_path_with_unicode_and_spaces`：在临时目录下创建名为 `测试 目录` 的子目录，把 `DB_PATH` 指向其中，调用 `init_db()` 并写入一条记录，断言可正常读回。
  - `test_db_fixture_initializes_schema`：使用 `db` fixture，断言 `review_session`、`agent_message`、`review_vote` 三张表存在。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_harness_db.py -q`；预期因 `_db_path` 不存在、fixture 未定义而失败。
- [ ] **步骤 3：实现**：
  - 在 `database.py` 增加 `_db_path()`，把 `get_conn()` 中的连接路径改为 `_db_path()`，删除模块级 `DB_PATH` 常量的使用。
  - 在 `tests/conftest.py` 实现 `isolated_db_path`（自动使用）、`db` 两个 fixture；临时路径由 pytest `tmp_path` 提供。
  - 不在 fixture 中调用 `init_db()` 的用例保持数据库文件不存在，直到显式初始化。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_harness_db.py -q`；预期全部通过，且仓库根目录不出现 `review.db`。
- [ ] **步骤 5：提交**：提交信息 `test: 支持按调用解析数据库路径并隔离测试库`。

## 任务 3：可编程模型替身 FakeAgent

**文件**
- 新建：`tests/fakes.py`
- 新建：`tests/test_fake_agent.py`
- 修改：`tests/conftest.py`（新增 `fake_agent` fixture）

**接口**
- 消费：`agent.agent_service.call_agent`（该函数由“智能体调度与评审流程”计划定义；本任务用 `monkeypatch.setattr(..., raising=False)` 安装，未实现时也能安装）。
- 产出：
  - `FakeAgent` 可调用对象，签名与 `call_agent` 一致：`(agent_key: str, stage: str, user_prompt: str) -> str`。
  - `queue(stage: str, agent_key: str, *responses: str | Exception | Callable[[], str]) -> None`：为指定“阶段 + 角色”追加响应队列，先进先出；响应可以是字符串、异常实例，或无参可调用对象（调用时执行并返回字符串，用于阻塞/同步测试）。
  - `set_default(stage: str, response: str | Exception | Callable[[], str]) -> None`：该阶段所有角色的兜底响应。
  - `calls`：按发生顺序记录 `(agent_key, stage, user_prompt)`。
  - 阶段名固定为：`round1`、`round2`、`report`、`report_retry`。
  - 行为：无匹配响应时抛出带阶段与角色信息的 `AssertionError`；响应为异常实例时原样抛出；响应为可调用对象时执行并返回其结果；内部用锁保护队列，可在多线程下使用。
  - fixture `fake_agent`：创建替身并安装到 `agent.agent_service`，用例结束后自动还原；同时清空 `calls`。
- 约束：替身不得访问网络、不得读写数据库。

- [ ] **步骤 1：编写失败测试** `tests/test_fake_agent.py`：
  - `test_queue_returns_responses_in_order`：为 `("report", "product")` 依次排队两个响应，断言两次调用的返回值顺序一致。
  - `test_default_response_is_used`：设置 `report` 阶段默认响应，断言任意角色调用都返回该值。
  - `test_missing_response_raises_with_context`：未配置时调用，断言异常信息同时包含阶段名与角色 key。
  - `test_exception_response_is_raised`：排队一个 `RuntimeError`，断言调用时原样抛出。
  - `test_callable_response_is_invoked`：排队一个无参可调用对象，断言调用时被执行并返回其字符串结果。
  - `test_calls_are_recorded`：调用两次后断言 `calls` 的长度、顺序、角色与阶段正确。
  - `test_thread_safety`：用 8 个线程并发消费同一 `("report", "tester")` 队列中的 8 个不同响应，断言每个响应恰好被返回一次、无重复无丢失。
  - `test_fixture_patches_service`：使用 `fake_agent` fixture，断言 `agent.agent_service.call_agent` 已被替换为替身。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_fake_agent.py -q`；预期失败。
- [ ] **步骤 3：实现**：在 `tests/fakes.py` 实现 `FakeAgent`（队列、默认值、调用记录、锁）；在 `tests/conftest.py` 增加 `fake_agent` fixture，并使用 `raising=False` 安装。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_fake_agent.py -q`；预期全部通过。
- [ ] **步骤 5：提交**：提交信息 `test: 添加可编程模型替身与线程安全测试`。

## 任务 4：TestClient 与全局网络守卫

**文件**
- 修改：`tests/conftest.py`（新增 `client`、`no_network` fixture）
- 新建：`tests/test_harness_client.py`

**接口**
- 消费：`main.app`、`db` fixture。
- 产出：
  - fixture `client`：以上下文管理器方式启动 `TestClient(main.app)`，触发 FastAPI lifespan（含 `init_db()`）；依赖 `db` fixture。
  - fixture `no_network`（自动启用）：替换 `requests.post` 为立即抛出 `AssertionError("测试中禁止真实网络请求")` 的函数；带 `@pytest.mark.allow_network` 标记的用例跳过替换。
- 约束：网络守卫必须在所有测试中默认生效；不得影响 `httpx` 的 TestClient 内部调用（TestClient 不走 `requests`）。

- [ ] **步骤 1：编写失败测试** `tests/test_harness_client.py`：
  - `test_client_serves_docs`：`GET /docs` 返回 200。
  - `test_network_guard_blocks_requests_post`：直接调用 `requests.post`，断言抛出 `AssertionError` 且信息包含“禁止”。
  - `test_network_guard_allows_marked_test`：标记 `allow_network` 后调用 `requests.post` 到不可达地址，断言抛出的是连接类异常而非 `AssertionError`（证明守卫被跳过）。该用例不得实际访问外网，使用 `127.0.0.1:1`。
  - `test_client_uses_temporary_database`：使用 `client` fixture 触发 lifespan 后，通过 `database.get_conn` 直接插入一条 `review_session` 记录，断言该记录出现在当前 `DB_PATH` 指向的临时库中，且项目根目录不生成 `review.db`。
- [ ] **步骤 2：运行确认失败**：`python -m pytest tests/test_harness_client.py -q`；预期因 fixture 未定义失败。
- [ ] **步骤 3：实现**：在 `tests/conftest.py` 增加 `client` 与 `no_network` fixture；`no_network` 读取 `request.node.get_closest_marker("allow_network")` 决定是否跳过；在 `pytest.ini` 注册 `allow_network` 标记。
- [ ] **步骤 4：运行确认通过**：`python -m pytest tests/test_harness_client.py -q`；预期全部通过。
- [ ] **步骤 5：提交**：提交信息 `test: 添加 FastAPI 测试客户端与网络隔离守卫`。

## 任务 5：测试基座验收

**文件**
- 不新增文件；必要时修正前四个任务的配置与注释。

**接口**
- 消费：任务 1-4 的全部产物。
- 产出：一条可重复执行的测试命令与稳定的基座。

- [ ] **步骤 1：全量运行**：`python -m pytest -q`；预期全部通过，无网络请求，仓库根目录无新数据库文件。
- [ ] **步骤 2：重复运行**：连续执行两次，断言结果一致（验证 fixture 清理无状态残留）。
- [ ] **步骤 3：检查工作区**：`git status` 确认只包含预期文件；确认 `review.db` 未被创建或未被跟踪。
- [ ] **步骤 4：提交**：若步骤 1-3 有修正，提交信息 `test: 完善测试基座验收`；无修正则跳过提交。
