# 后端模块文档

本目录描述 `src/` 下后端各模块的职责、关键接口、数据契约与测试对应关系。需求基线为 [`docs/PROJECT_PRD_V1.md`](../PROJECT_PRD_V1.md)。

## 模块索引

| 模块 | 代码位置 | 文档 | 主要职责 |
| --- | --- | --- | --- |
| 数据层 | [`src/database.py`](../../src/database.py) | [数据层](数据层/README.md) | SQLite 建表、迁移、状态抢占、结果事务化写入与查询 |
| 智能体调度 | [`src/agent/agent_service.py`](../../src/agent/agent_service.py) | [智能体调度](智能体调度/README.md) | 模型调用、两轮评审、主席报告与总流程编排 |
| 提示词模板 | [`src/agent/prompts.py`](../../src/agent/prompts.py) | [提示词模板](提示词模板/README.md) | 五位角色的 System Prompt 与轮次模板 |
| 计票规则 | [`src/agent/agent_service.py`](../../src/agent/agent_service.py) | [计票规则](计票规则/README.md) | 4 张票校验、结论计算与结论追加 |
| 报告与导出 | [`src/reporting.py`](../../src/reporting.py) | [报告与导出](报告与导出/README.md) | 投票表、结论摘要与 Markdown 导出组装 |
| 接口层 | [`src/api/routes.py`](../../src/api/routes.py)、[`src/main.py`](../../src/main.py) | [接口层](接口层/README.md) | 上传、评审启动、会话查询、导出与错误映射 |
| 配置与运行 | [`src/main.py`](../../src/main.py)、`.env.example` | [配置与运行](配置与运行/README.md) | 环境变量、启动方式、日志与安全边界 |
| 测试基础设施 | [`tests/`](../../tests) | [测试基础设施](测试基础设施/README.md) | 临时数据库、模型替身、网络隔离与测试报告 |

## 代码结构

```text
src/
├── __init__.py
├── main.py                 # FastAPI 应用、静态资源托管、参数错误处理
├── database.py             # SQLite 数据访问
├── reporting.py            # Markdown 报告与导出
├── agent/
│   ├── __init__.py
│   ├── agent_service.py    # 模型调用与评审编排
│   └── prompts.py          # 角色 Prompt 与模板
└── api/
    ├── __init__.py
    └── routes.py           # /api/* 路由

main.py                     # 兼容入口：from src.main import app
```

> 根目录 `main.py` 只做转发，保证 `uvicorn main:app` 与 `python main.py` 继续可用；新增后端代码一律放在 `src/`。
