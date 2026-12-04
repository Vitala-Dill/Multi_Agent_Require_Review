# 接口层

## 职责

接口层由 `src/api/routes.py` 与 `src/main.py` 组成，负责：

- 上传需求文档并创建会话；
- 同步启动并完成一次评审；
- 查询会话列表与详情；
- 导出 Markdown 报告；
- 统一中文错误码与错误信息；
- 托管静态前端与 `/docs`。

## 接口清单

| 方法 | 路径 | 说明 | 成功响应 |
| --- | --- | --- | --- |
| POST | `/api/upload` | 上传 `.md` / `.markdown` / `.txt`，创建 `pending` 会话 | `{session_id, title, file_name, status}` |
| POST | `/api/review/{session_id}` | 同步评审；body 可传 `{"rounds": 1-2}` | `{session_id, status: "done", verdict, messages, votes, report}` |
| GET | `/api/sessions` | 会话列表 | `{sessions: [...]}` |
| GET | `/api/sessions/{session_id}` | 会话详情、文档、发言与 4 张票 | `{session, document, messages, votes}` |
| GET | `/api/sessions/{session_id}/export` | 导出 Markdown | `text/markdown; charset=utf-8` |
| GET | `/` | 静态工作台页面 | HTML |
| GET | `/docs` | FastAPI 接口文档 | Swagger UI |

## 上传校验

`POST /api/upload` 按以下顺序校验，任一失败返回 400 中文 `detail`，且不创建会话：

1. 文件名只保留 basename，消除路径穿越；
2. 后缀必须为 `.md` / `.markdown` / `.txt`；
3. 读取字节数，不得超过 2MB；
4. 使用 UTF-8 解码；
5. 去除空白后不得为空；
6. 正文长度不得超过 `MAX_DOC_CHARS`（默认 30000，按解码后的字符数计算）。

成功后标题取文件名去扩展名，会话状态为 `pending`。

## 启动评审

`POST /api/review/{session_id}` 是同步接口，执行顺序：

1. 校验 `rounds`：仅 1 或 2，默认 2；类型错误或越界返回 400；
2. 读取会话：不存在返回 404；缺少正文返回 400；
3. `claim_session()` 原子抢占：并发或状态不允许时返回 409；
4. 调用 `run_review(document, rounds)`，模型调用期间不持有数据库连接；
5. 成功时 `save_review_result()` 一次性写入消息、4 张票、结论与报告，状态置 `done`，返回 200；
6. 任一失败时清理半成品、标记 `failed`，返回 502。

`rounds` 语义：

| 值 | 行为 |
| --- | --- |
| 1 | 仅依次陈述，随后主席汇总、投票并生成报告 |
| 2 | 依次陈述 + 一轮交叉辩论（默认） |

## 状态与错误码

| 状态码 | 场景 |
| --- | --- |
| 400 | 文件类型/大小/编码/空文件/字符超限、缺少文档、`rounds` 非法、导出时报告未生成 |
| 404 | 会话不存在 |
| 409 | 会话正在评审或已完成，不能重复启动 |
| 502 | API Key 缺失、模型/网络失败、报告或投票校验失败、结果保存失败 |

502 的 `detail` 使用中文固定文案，不回传堆栈、内部路径、API Key 或上游响应体；`_safe_error_detail` 会额外抹掉可能出现的 API Key。

## 列表与详情

- `GET /api/sessions` 每项含 `id`、`title`、`file_name`、`status`、`verdict`、`rounds`、`created_at`；
- `GET /api/sessions/{session_id}` 返回完整会话、文档正文、各轮消息与 4 张票；
- 旧会话没有票数时 `votes` 返回空数组；`verdict` 为 `null` 不报错；
- `running` 会话在同步流程完成前不写入结果，因此消息、票数为空，报告与结论为 `null`。

## 导出

`GET /api/sessions/{session_id}/export`：

- 会话不存在返回 404；
- `final_report` 为空返回 400；
- 成功返回 `text/markdown; charset=utf-8`，文件名为 `review_{session_id}.md`；
- 正文由 `reporting.build_export_markdown` 统一组装，路由不重复拼装章节。

## 静态托管

`src/main.py`：

- `lifespan` 中调用 `init_db()`；
- 挂载 `/static` 到仓库根目录的 `static/`；
- `/` 返回 `static/index.html`；
- 注册 `RequestValidationError` 处理器，把参数错误统一为 400 中文提示；
- 根目录 `main.py` 仅做 `from src.main import app` 转发。

## 测试

- `tests/backend/test_api_upload.py`：上传类型、大小、编码、空文件、字符上限与路径穿越；
- `tests/backend/test_api_review.py`：状态机、成功/失败、重试、并发 409、轮次校验、错误映射；
- `tests/backend/test_api_sessions.py`：列表、详情、旧会话与导出；
- `tests/frontend/test_frontend_static.py`：静态页面与资源冒烟。

## 相关文档

- 需求：[PRD §8 接口设计、§9 前端需求](../../PROJECT_PRD_V1.md)
- 实施计划：[接口层-plan.md](../../design/plans/接口层-plan.md)
