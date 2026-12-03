# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

基于 Claude 的多智能体需求文档评审系统。**需求基线为 `docs/PROJECT_PRD_V1.md`（V1.0）**：目标形态是四个评审角色（产品经理、系统架构师、测试工程师、用户体验）先独立陈述、再交叉辩论，由评审主席提炼 1-6 个议题并组织逐议题投票，程序计票后生成 Markdown 评审报告。当前代码仍为三个评审角色、两轮辩论、无投票；开发新功能时以 PRD 为准。文档、Prompt、界面文案和代码注释均使用中文，新增内容应保持一致。

## 常用命令

```bash
pip install -r requirements.txt

# 开发模式启动（自动重载）
uvicorn main:app --reload
# 或
python main.py

# 访问接口文档
# http://127.0.0.1:8000/docs
```

- 没有测试套件、lint 或格式化配置；不要声称存在这些命令。
- 数据库文件由 `DB_PATH` 决定（默认 `review.db`），路径相对于**启动时的工作目录**，需在项目根目录启动。
- git 状态与远端以 `git status` / `git remote -v` 为准。

## 架构

```
浏览器 → FastAPI (main.py → api/routes.py)
          → Agent 调度 (agent/agent_service.py)
              → 产品经理 / 架构师 / 测试工程师 / 用户体验（PRD 目标） / 评审主席 → Claude HTTP API (requests)
          → SQLite (database.py)
```

关键设计点：

- **API 调用不走 SDK**：`agent/agent_service.py` 用 `requests` 直接 POST `{ANTHROPIC_BASE_URL}/v1/messages`，因此 `.env` 中的 `ANTHROPIC_BASE_URL` 可指向代理。配置在 `main.py` 和 `agent_service.py` 中分别 `load_dotenv()`。
- **评审流程同步阻塞**：`POST /api/review/{session_id}` 是同步 endpoint，在请求内依次完成第 1 轮 3 次调用、第 2 轮 3 次、主席 1 次，共 7 次（当前实现），耗时可达数分钟。`rounds=1` 只跑第 1 轮，`rounds>=2` 跑第 1+2 轮；**当前 `rounds=3` 不会追加第三轮**。PRD V1.0 要求标准流程改为 4 位评审的陈述 + 辩论 + 议题 + 投票 + 报告（共 14 次调用），2:2 平票时额外调用主席裁决。超时由 `CLAUDE_TIMEOUT` 控制（单次调用）。
- **`run_review()` 不写数据库**，仅返回 `{messages, report}`（PRD 目标为 `{messages, issues, votes, report}`）；持久化由 routes 层完成。
- **会话状态机**：`pending → running → done | failed`。仅 `pending`/`failed` 可启动复审；`running` 返回 409，`done` 也返回 409（需重新上传）。当前启动逻辑是 check-then-set，存在并发竞态；PRD 要求改为原子条件更新（`UPDATE ... WHERE status IN ('pending','failed')` 并检查受影响行数）。
- **Prompt 模板约束**：`agent/prompts.py` 中的模板通过 `str.format` 填充，仅允许占位符 `{document}`、`{opinions}`、`{discussion}`。模板正文中**不能出现其他花括号**，否则会抛 KeyError/ValueError。PRD 要求新增议题提炼、投票与平票裁决模板并输出 JSON；实现时需改用 `string.Template`（`$document` 等占位符）或双花括号转义，避免与 JSON 花括号冲突。
- **角色定义单一来源**：所有 Agent 的 system prompt 和轮次模板都在 `agent/prompts.py` 的 `AGENTS` 字典中；`agent_service.py` 的 `REVIEWER_KEYS`/`MODERATOR_KEY` 决定执行顺序。新增评审角色需同时改这两处。PRD 目标新增 `ux`（用户体验）角色，以及议题提炼、逐议题投票、平票裁决模板。
- **上传限制**（`api/routes.py`）：仅 `.md`/`.markdown`/`.txt`，UTF-8 编码，≤2MB，非空。PRD 额外要求正文 ≤30,000 字符（`MAX_DOC_CHARS`），超限拒绝；当前未实现。
- **前端是占位页面**：`static/index.html` 只有接口说明，尚未实现实际 UI；`main.py` 将 `/static` 挂载并提供 `/` 返回该文件。PRD P1 要求实现会话列表、上传、会议页（5 个智能体、轮次发言、议题、投票矩阵）与报告导出。

## 数据层（database.py）

标准库 `sqlite3`，无 ORM。当前三张表：

- `sessions`：`id`（uuid hex）、`title`、`file_name`、`status`、`final_report`、`created_at`
- `documents`：会话的需求文档正文（`get_document` 取最新一条）
- `messages`：每轮每条意见，`round` + `agent` + `agent_name`

PRD 目标新增 `issues`（议题）与 `votes`（表决）两张表，并给 `sessions` 增加 `verdict` 字段；当前尚未实现。

表通过 `init_db()` 在 FastAPI lifespan 中创建；所有访问走 `get_conn()` 上下文管理器（自动 commit/close）。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/upload` | 上传文档，创建会话 |
| POST | `/api/review/{session_id}` | 启动评审，body 可传 `{"rounds": 1-3}` |
| GET | `/api/sessions` | 会话列表 |
| GET | `/api/sessions/{session_id}` | 会话详情 + 文档 + 历史意见 |
| GET | `/api/sessions/{session_id}/export` | 导出完整 Markdown 报告 |

`rounds` 语义（PRD 目标）：1 = 仅独立陈述；2 = 陈述 + 一轮辩论；3 = 陈述 + 两轮辩论。当前 `rounds=3` 尚未追加第三轮。PRD 要求评审响应新增 `verdict`、`issues`、`votes`，详情与导出也需包含议题和投票矩阵。

## 配置项（.env）

`ANTHROPIC_API_KEY`（必填）、`CLAUDE_MODEL`（默认 `claude-opus-5-5`）、`ANTHROPIC_BASE_URL`、`CLAUDE_MAX_TOKENS`、`CLAUDE_TIMEOUT`、`DB_PATH`。PRD 目标新增 `MAX_DOC_CHARS`（默认 30000），当前未实现。缺少 API Key 时调用会抛 `RuntimeError`，路由层将其转为 502 并把会话标记为 `failed`。

需求基线位于 `docs/PROJECT_PRD_V1.md`（V1.0）；`docs/项目设计文档.md` 为 V0 初稿，内容已整合并保留作历史版本。

## 工作流约定（个人习惯）

- **文档必须复核**：任何文档产出（PRD、设计文档、评审报告、Prompt 文案、界面文案、CLAUDE.md 等）生成或修改后，先由 AI 自动复核（事实准确性、与 PRD 和代码的一致性、表述与格式），把复核结论与问题清单呈现给用户；用户明确审核通过后，才能 commit 和 push。未经用户确认不得提交或推送文档类变更。
- **会话结束提交并推送**：每次会话结束、改动完成后，将本项目的全部产物提交到本地 git 仓库，并 push 到远程仓库 `https://github.com/Vitala-Dill/Multi_Agent_Require_Review.git`（`origin` 已指向该地址；文档类变更须先满足上一条的复核要求）。提交前检查 `git status` 与 `git remote -v`；`.env`、数据库文件等已被 `.gitignore` 排除，不得提交。
