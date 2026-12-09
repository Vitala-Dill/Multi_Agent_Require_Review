# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

基于大模型的多智能体需求文档评审系统（当前通过 Anthropic 兼容端点接入 DeepSeek `deepseek-flash`）。**需求基线为 `docs/PROJECT_PRD_V1.md`（V1.7）**：目标形态是四个评审角色（产品经理、系统架构师、测试工程师、用户体验设计师）按固定顺序依次陈述、再进行一轮交叉辩论，由评审主席读取需求文档与全部发言，汇总问题、模拟四位专家投票，输出四段式 Markdown 报告与投票 JSON；程序解析 JSON、计算结论并把“评审最终结论”追加到报告。当前代码已实现四位评审、两轮流程、主席 JSON 投票、四段报告结构校验、投票校验重试、`verdict`、原子状态抢占、同步与 SSE 流式评审、模型调用预算与 token/耗时日志、`MAX_DOC_CHARS` 与原生静态前端；前端提供会话列表、上传、会议详情、流式发言、投票/结论/报告与 Markdown 导出。文档、Prompt、界面文案和代码注释均使用中文，新增内容应保持一致。

## 常用命令

```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt

# 开发模式启动（自动重载）
uvicorn main:app --reload
# 或
python main.py
# 也可直接指向 src 包入口
uvicorn src.main:app --reload

# 运行测试
python -m pytest

# 真实模型端到端（默认跳过，会产生真实调用费用）
RUN_REAL_E2E=1 python -m pytest tests/backend/test_e2e_deepseek.py -q

# 访问接口文档
# http://127.0.0.1:8000/docs
```

- 后端代码统一位于 `src/`；根目录 `main.py` 只做 `from src.main import app` 转发。模块文档位于 `docs/backend/<模块>/README.md`，索引见 `docs/backend/README.md`。
- 测试位于 `tests/backend/`（后端）与 `tests/frontend/`（前端静态资源），使用 `pytest`（已列入 `requirements-dev.txt`），运行 `python -m pytest`；没有 lint 或格式化配置。最近一次后端测试报告位于 `tests/backend/单元测试报告.md`。默认链路只使用真实模型；`tests/fakes.py` 的 `FakeAgent` 与临时假模型 HTTP 桩仅用于测试/验收，不进入默认链路，仓库内不包含假模型服务。
- 真实 DeepSeek 端到端用例由 `RUN_REAL_E2E=1` 显式开启，默认回归中跳过。
- 数据库文件由 `DB_PATH` 决定（默认 `review.db`），路径相对于**启动时的工作目录**，需在项目根目录启动。
- git 状态与远端以 `git status` / `git remote -v` 为准。

## 架构

```
浏览器 → FastAPI (src/main.py → src/api/routes.py)
          → Agent 调度 (src/agent/agent_service.py)
              → 产品经理 / 架构师 / 测试工程师 / 用户体验设计师 / 评审主席 → 模型 HTTP API（Anthropic 兼容，requests）
          → SQLite (src/database.py)
```

关键设计点：

- **API 调用不走 SDK**：`src/agent/agent_service.py` 用 `requests` 直接 POST `{ANTHROPIC_BASE_URL}/v1/messages`，兼容 Anthropic 协议；当前 `.env` 指向 DeepSeek 的 `https://api.deepseek.com/anthropic`，模型为 `deepseek-flash`。请求同时发送 `x-api-key` 与 `Authorization: Bearer`，便于兼容不同代理/端点。配置在 `src/main.py` 和 `agent_service.py` 中分别 `load_dotenv()`；缺少 API Key 时在 `call_claude` 内直接报错。
- **评审同步执行**：`POST /api/review/{session_id}` 先校验会话与文档，再用 `claim_session()` 原子抢占；成功后同步调用 `run_review(document, rounds)`，模型调用期间不持有数据库连接；成功用 `save_review_result()` 一次性写入消息、4 张票、报告与结论并置 `done`，返回 200。4 位评审按固定顺序依次发言，每位看到此前全部发言；`rounds=2` 时进行第 1 轮陈述 + 第 2 轮辩论，再调用主席 1 次，共 9 次；`rounds=1` 只跑第 1 轮，共 5 次。`rounds` 仅允许 1-2 的严格整数，传 3、字符串或布尔值返回 400。主席输出的投票 JSON、票数、角色顺序、枚举或理由校验失败时，会用修正提示重试 1 次。超时由 `CLAUDE_TIMEOUT` 控制（单次调用）；单次评审总时长由 `REVIEW_TIMEOUT` 控制（默认 900 秒），每次调用超时取两者较小值，超出总时长立即终止并清理。模型/网络/输出校验/保存失败时，`clear_session_results()` + `mark_session_failed()` 清理并返回 502；清理异常只记服务端日志，不覆盖原始 502。
- **流式评审（前端默认）**：`POST /api/review/{session_id}/stream` 复用同一套校验与原子抢占，返回 `text/event-stream`。服务端在线程中执行 `run_review(..., on_message, on_start, on_token)`，按事件推送：`agent_start`（角色/轮次开始）、`delta`（合并后的 token 片段）、`message`（单条发言完成）、`report_reset`（清空上一次报告片段）、`phase`（进入主席汇总）、`report_delta`（主席报告正文片段）、`done`（完整结果已落库）与 `error`（中文失败原因）；进入主席阶段时先推送 `report_reset`，再推送 `phase`。`_LiveTokenStreamer` 将评审 token 合并为约 24 字符的 delta；主席 `report`/`report_retry` 阶段逐段推送报告正文，但只保留 `<!--VOTES_JSON-->` 之前的内容，标记后的投票 JSON 不下发；校验失败重试前再次推送 `report_reset`。成功时仍用 `save_review_result()` 一次性持久化并推送 `done`；失败清理会话并推送 `error`。每 15 秒发送 `: ping` 心跳；客户端断开不会中止后台线程，结果仍会落库。
- **模型调用与主席输出**：所有模型调用通过 `call_agent(agent_key, stage, user_prompt)`（`stage` 为 `round1`/`round2`/`report`/`report_retry`，仅用于测试替身定位）；它取 `AGENTS[agent_key]["system"]`，默认调用 `call_claude`；当流式端点设置 token sink 时改用 `call_claude_stream`，逐段回调 `on_token`。`call_claude_stream` 解析 Anthropic SSE 的 `content_block_delta`，从 `message_start`/`message_delta` 读取 usage；端点不返回 `text/event-stream` 时回退为普通 JSON。主席输出必须包含且仅包含一次 `<!--VOTES_JSON-->`：标记前为报告，须按 `评审概述 → 主要风险清单 → 优化建议清单 → 投票汇总` 顺序包含四段（接受 `## 评审概述` 与 `## 一、评审概述` 两种标题）；标记后为投票 JSON，必须是字典；4 张票的角色顺序固定为 `product → architect → tester → ux`，乱序、重复、未知角色、非法枚举或空/标签理由直接失败。切分、四段结构或投票校验失败时用修正提示重试 1 次（`report_retry`），第二次仍失败抛 `RuntimeError`；`requests` 网络异常与缺少 API Key 不进入重试。
- **阻断项与建议项**：四位评审的 System Prompt 要求把问题分为「阻断项」（不解决就无法开发、无法验收或存在不可接受风险）与「建议项」（文档可更完整、方案可更优，但不影响开发）；只有阻断项影响结论建议，发言末尾输出「结论建议」与「阻断项」。主席按同一口径投票：专家写「阻断项：无」时不得投「不通过」或「有条件通过」；建议项、补充测试用例、性能基线、实现或发布流程优化不得作为不通过或有条件通过的理由。第 1 轮与第 2 轮模板均要求区分阻断项/建议项并给出结论建议；最终结论仍由程序按 4 张票计算。
- **调用上限与可观测性**：`run_review()` 通过 `call_budget()` 建立单次评审预算（`MAX_MODEL_CALLS`，默认 10；`REVIEW_TIMEOUT`，默认 900 秒），`call_claude()` 与 `call_claude_stream()` 在发请求前消费一次额度并检查剩余时长，流式读取过程中也会检查总时长；超出直接抛 `RuntimeError` 并走失败清理。`REPORT_RETRY_LIMIT` 固定为 1，仅主席输出校验失败会重试；网络/鉴权/HTTP 非 200 不重试；HTTP 非 200 与 SSE `error` 事件只返回固定中文提示，不回传上游响应体。每次调用输出一行 JSON 日志（`event=model_call`，含 agent、stage、model、thinking、input/output tokens、elapsed_ms、call_index/limit），每次评审输出 `event=review_summary` 汇总调用数、token 与总耗时。DeepSeek 默认 `MODEL_THINKING=disabled`，避免 thinking 占用报告输出预算。
- **`run_review()` 不写数据库**，返回 `{messages, votes, report, verdict}`；它直接编排 `run_round1`/`run_round2`/`generate_report`，不访问数据库。`run_review_session()` 保留为边生成边写消息的辅助函数；接口层使用 `run_review()` + `save_review_result()` 一次性持久化。
- **会话状态机**：`pending → running → done | failed`。仅 `pending`/`failed` 可启动复审；`running` 返回 409，`done` 也返回 409（需重新上传）。启动通过 `database.claim_session()` 的原子条件更新（`UPDATE ... WHERE status IN ('pending','failed')` 并检查 `rowcount`）抢占，成功时进入 `running` 并清理上一次失败留下的消息与投票；同步/流式评审成功后置 `done`，失败清理后置 `failed`，避免并发重复启动。
- **Prompt 模板约束**：`src/agent/prompts.py` 中的模板通过 `str.format` 填充，仅允许占位符 `{document}`、`{history}`、`{opinions}`、`{discussion}`。模板正文中**不能出现其他花括号**，否则会抛 KeyError/ValueError。主席输出四段报告与 4 张票的投票 JSON（以 `<!--VOTES_JSON-->` 标记），JSON 字段说明只放在不参与格式化的 System Prompt 中；程序解析 JSON、计算结论并把“评审最终结论”追加为第五段。若后续轮次模板需要 JSON 示例，必须改用 `string.Template`（`$document` 等占位符）或双花括号转义。
- **角色定义单一来源**：所有 Agent 的 system prompt 和轮次模板都在 `src/agent/prompts.py` 的 `AGENTS` 字典中；`agent_service.py` 的 `REVIEWER_KEYS`/`MODERATOR_KEY` 决定执行顺序。新增评审角色需同时改这两处。当前已包含 `ux`（用户体验设计师）角色；主席负责汇总、模拟四位专家投票并输出报告。
- **上传限制**（`src/api/routes.py`）：仅 `.md`/`.markdown`/`.txt`，UTF-8 编码，≤2MB，非空，正文 ≤`max_doc_chars()`；`MAX_DOC_CHARS` 每次请求读取，默认 30000，空串/非整数/≤0 回退默认值，超限返回 400。
- **前端是原生静态三页**：工作台 `static/index.html`、会议页 `static/meeting.html`、报告页 `static/report.html`，共用 `static/styles.css` 与 `static/app.js`，无构建、无第三方依赖；`src/main.py` 挂载 `/static` 并提供 `/`、`/meeting.html`、`/report.html` 页面路由。UI 采用 `docs/design/ui` 的浅色橘调评审控制台原型。工作台包含最近一次评审摘要、会话列表/状态筛选与拖拽/点击上传；会议页包含会议议程、参会角色、需求正文、流式发言、投票汇总与报告预览；报告页按四段报告与程序追加的最终结论渲染，支持打印与 Markdown 导出。评审默认走 `POST /api/review/{session_id}/stream`：按钮 loading 并禁用，SSE 逐段显示四位评审的发言并边接收边渲染 Markdown，第二轮与主席汇总通过议程/阶段条切换；主席阶段同步增量渲染四段报告正文（投票 JSON 不下发），流结束后刷新详情并展示投票与报告。20 分钟无响应时中止并提示；连接中断后若会话仍为 `running`，回退为每 5 秒轮询详情；打开已处于 `running` 的会话时同样轮询。409/502 直接展示后端中文 `detail`；动态内容与 Markdown 正文统一用 `textContent`/DOM 节点写入，不使用 HTML 注入。

## 数据层（src/database.py）

标准库 `sqlite3`，无 ORM。当前三张表：

- `review_session`：会话与需求正文内联，含 `id`（uuid hex）、`title`、`file_name`、`requirement_content`、`status`、`verdict`、`final_report`、`rounds`、`create_time`
- `agent_message`：每轮每条意见，`round` + `agent` + `agent_name`
- `review_vote`：4 张模拟专家票，`agent` + `agent_name` + `vote` + `vote_comment`，`(session_id, agent)` 唯一

`init_db()` 使用 `CREATE TABLE IF NOT EXISTS` 创建三张表；`get_conn()` 每次连接启用 `PRAGMA foreign_keys = ON`。PRD V1.5 不使用 `issues` 表，也不保存逐议题投票。

表通过 `init_db()` 在 FastAPI lifespan 中创建；所有访问走 `get_conn()` 上下文管理器（自动 commit/close）。状态流转使用 `claim_session()`（单条条件 UPDATE 抢占并清空旧结果）与 `mark_session_failed()`（评审失败时置 `failed` 并清空报告与结论）。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/upload` | 上传文档，创建会话 |
| POST | `/api/review/{session_id}` | 同步启动并完成评审；body 可传 `{"rounds": 1-2}`；成功 200，失败 502 |
| POST | `/api/review/{session_id}/stream` | SSE 流式评审；依次推送 `agent_start` / `delta` / `message` / `report_reset` / `phase` / `report_delta`，最终 `done` 或 `error`；body 可传 `{"rounds": 1-2}` |
| GET | `/api/sessions` | 会话列表（含 `verdict`） |
| GET | `/api/sessions/{session_id}` | 会话详情 + 文档 + 历史意见 + 4 张票 + 最终报告（在 `session.final_report`） |
| GET | `/api/sessions/{session_id}/export` | 导出 Markdown（会议信息、最终结论、投票汇总表、各轮发言、最终报告） |

`rounds` 语义：1 = 仅依次陈述；2 = 依次陈述 + 一轮辩论（默认）。同步启动接口成功时返回 `{session_id, status: "done", verdict, messages, votes, report}`；失败返回 502 中文 `detail`，不泄漏堆栈或 API Key。流式接口在 `done` 事件中返回同样的结果对象，`error` 事件返回 `{"detail": "..."}`；断线不终止后台评审。列表、详情与导出分别返回 `{sessions: [...]}`、`{session, document, messages, votes}` 与 `text/markdown; charset=utf-8`（文件名 `review_{session_id}.md`）。导出正文由 `reporting.build_export_markdown` 统一组装。

## 配置项（.env）

`ANTHROPIC_API_KEY`（必填）、`CLAUDE_MODEL`（默认 `claude-opus-5-5`，当前部署 `deepseek-flash`）、`ANTHROPIC_BASE_URL`（默认 `https://api.anthropic.com`，当前部署 `https://api.deepseek.com/anthropic`）、`CLAUDE_MAX_TOKENS`（默认 4096，当前部署 8192）、`CLAUDE_TIMEOUT`（默认 180）、`REVIEW_TIMEOUT`（默认 900）、`MODEL_THINKING`（默认 `disabled`）、`MAX_MODEL_CALLS`（默认 10）、`LOG_LEVEL`（默认 `INFO`）、`DB_PATH`（默认 `review.db`）、`MAX_DOC_CHARS`（默认 30000）。缺少 API Key 时启动接口在首次模型调用时收到 `RuntimeError`，清理半成品、将会话标记为 `failed` 并返回 502。

需求基线位于 `docs/PROJECT_PRD_V1.md`（V1.7）；`docs/项目设计文档.md` 为 V0 初稿，内容已整合并保留作历史版本。验收与交付记录位于 `docs/验收与交付_V1.5.md`。后端各模块说明位于 `docs/backend/<模块>/README.md`。

## 工作流约定（个人习惯）

- **文档必须复核**：任何文档产出（PRD、设计文档、评审报告、Prompt 文案、界面文案、CLAUDE.md 等）生成或修改后，先由 AI 自动复核（事实准确性、与 PRD 和代码的一致性、表述与格式），把复核结论与问题清单呈现给用户；用户明确审核通过后，才能 commit 和 push。未经用户确认不得提交或推送文档类变更。
- **会话结束提交并推送**：每次会话结束、改动完成后，将本项目的全部产物提交到本地 git 仓库，并 push 到远程仓库 `https://github.com/Vitala-Dill/Multi_Agent_Require_Review.git`（`origin` 已指向该地址；文档类变更须先满足上一条的复核要求）。提交前检查 `git status` 与 `git remote -v`；`.env`、数据库文件等已被 `.gitignore` 排除，不得提交。
