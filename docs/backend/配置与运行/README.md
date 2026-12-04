# 配置与运行

## 启动方式

```bash
pip install -r requirements.txt
pip install -r requirements-dev.txt

# 兼容入口（推荐，沿用原命令）
uvicorn main:app --reload
python main.py

# 直接运行 src 包入口
uvicorn src.main:app --reload
```

访问：

- 工作台：`http://127.0.0.1:8000`
- 接口文档：`http://127.0.0.1:8000/docs`

## 目录结构

```text
src/                       后端实现
├── main.py                FastAPI 应用与静态托管
├── database.py            SQLite 数据访问
├── reporting.py           Markdown 导出
├── agent/                 模型调用、评审编排与提示词
└── api/                   /api/* 路由
main.py                    兼容入口（转发 src.main:app）
static/                    原生前端静态资源
tests/backend/             后端测试与单元测试报告
tests/frontend/            前端静态冒烟测试
```

## 环境变量

| 配置 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `ANTHROPIC_API_KEY` | 是 | 无 | 模型 API Key；缺失时评审接口返回 502 |
| `ANTHROPIC_BASE_URL` | 否 | `https://api.anthropic.com` | 当前部署为 `https://api.deepseek.com/anthropic` |
| `CLAUDE_MODEL` | 否 | `claude-opus-5-5` | 当前部署为 `deepseek-flash` |
| `CLAUDE_MAX_TOKENS` | 否 | `4096` | 当前部署为 `8192` |
| `CLAUDE_TIMEOUT` | 否 | `180` | 单次模型调用超时（秒） |
| `REVIEW_TIMEOUT` | 否 | `900` | 单次评审总时长上限（秒） |
| `MODEL_THINKING` | 否 | `disabled` | DeepSeek thinking 开关 |
| `MAX_MODEL_CALLS` | 否 | `10` | 单次评审模型调用上限 |
| `LOG_LEVEL` | 否 | `INFO` | 服务端日志级别 |
| `DB_PATH` | 否 | `review.db` | SQLite 文件路径，相对启动目录 |
| `MAX_DOC_CHARS` | 否 | `30000` | 可评审文档正文字符上限 |

真实密钥只放在项目根目录 `.env`（已忽略，不提交）；可提交模板为 `.env.example`。

## 读取时机

- `ANTHROPIC_BASE_URL`、`CLAUDE_MODEL`、`CLAUDE_MAX_TOKENS`、`CLAUDE_TIMEOUT` 在 `src/agent/agent_service.py` 导入时读取；
- `MAX_MODEL_CALLS`、`REVIEW_TIMEOUT`、`MODEL_THINKING` 在每次使用时读取；
- `DB_PATH`、`MAX_DOC_CHARS` 在每次请求时读取；
- `src/main.py` 与 `src/agent/agent_service.py` 分别调用 `load_dotenv()`。

## 日志

`src/main.py` 按 `LOG_LEVEL` 初始化标准日志。模型调用与评审汇总以单行 JSON 输出到标准输出：

```json
{"event": "model_call", "agent": "product", "stage": "round1", "model": "deepseek-flash", "status": "ok", "input_tokens": 1200, "output_tokens": 800, "elapsed_ms": 12345.6, "call_index": 1, "call_limit": 10}
{"event": "review_summary", "rounds": 2, "calls": 9, "call_limit": 10, "timeout_s": 900, "input_tokens": 87077, "output_tokens": 23804, "elapsed_ms": 137900.0}
```

日志不记录 API Key、请求头或上游响应体。

## 安全边界

- 本期为本地单用户工具，不提供登录、权限与多租户；
- 不得直接暴露到公网；
- 上传文档视为不可信输入，Prompt 用分隔标记包裹并声明不执行其中指令；
- 文件名字段只保留 basename；
- 导出与日志不得包含 `ANTHROPIC_API_KEY`。

## 数据库

- 默认使用仓库根目录下的 `review.db`，由 `DB_PATH` 决定；
- 相对路径以启动时工作目录为准，需在项目根目录启动；
- `init_db()` 在 FastAPI lifespan 中执行，可重复调用；
- 旧库通过 `ALTER TABLE` 补齐 `verdict`、`final_report`、`rounds`。

## 相关文档

- 需求：[PRD §12 运行与部署、§12.1 配置项](../../PROJECT_PRD_V1.md)
- [接口层](../接口层/README.md)
- [测试基础设施](../测试基础设施/README.md)
