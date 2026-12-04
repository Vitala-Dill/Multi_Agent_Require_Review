"""兼容启动入口。

后端实现已统一迁移到 ``src/`` 包；本文件只做转发，保证既有的
``uvicorn main:app`` 与 ``python main.py`` 命令继续可用。
"""

from src.main import app

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=True)
