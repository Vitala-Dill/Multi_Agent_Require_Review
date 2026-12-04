"""多智能体需求评审系统后端包。

模块划分：
- src/api：接口层，负责上传、评审启动、会话查询与导出；
- src/agent：智能体调度与提示词，负责评审批次编排与模型调用；
- src/database：SQLite 数据访问层；
- src/reporting：Markdown 报告格式化与导出；
- src/main.py：FastAPI 应用入口。
"""
