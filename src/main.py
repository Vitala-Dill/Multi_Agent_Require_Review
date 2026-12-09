"""FastAPI 主入口。"""

import logging
import mimetypes
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

_log_level = getattr(logging, os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO)
logging.basicConfig(
    level=_log_level,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from src.api.routes import router as api_router  # noqa: E402
from src.database import init_db  # noqa: E402

# src/main.py 位于 src/ 下，静态资源仍保留在仓库根目录的 static/。
ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT_DIR / "static"

# Windows 注册表可能把 .js 识别为 text/plain，显式注册以保证浏览器按脚本加载。
mimetypes.add_type("text/javascript", ".js")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="多智能体需求评审系统",
    description="基于 Claude 的多智能体需求文档评审与辩论系统",
    version="0.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def no_store_ui(request: Request, call_next):
    """本地开发时界面与静态资源不缓存，重启后立即生效。"""
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/index.html", "/meeting.html", "/report.html") or path.startswith(
        "/static/"
    ):
        response.headers["Cache-Control"] = "no-store"
    return response

app.include_router(api_router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_request: Request, exc: RequestValidationError):
    rounds_invalid = any(
        "rounds" in error.get("loc", ()) for error in exc.errors()
    )
    detail = "rounds 仅支持 1 或 2" if rounds_invalid else "请求参数不合法，请检查后重试"
    return JSONResponse(status_code=400, content={"detail": detail})


def _serve_page(name: str):
    page_file = STATIC_DIR / name
    if page_file.exists():
        return FileResponse(page_file)
    return JSONResponse(status_code=404, content={"detail": "页面不存在"})


@app.get("/", include_in_schema=False)
def index():
    return _serve_page("index.html")


@app.get("/index.html", include_in_schema=False)
def index_page():
    return _serve_page("index.html")


@app.get("/meeting.html", include_in_schema=False)
def meeting_page():
    return _serve_page("meeting.html")


@app.get("/report.html", include_in_schema=False)
def report_page():
    return _serve_page("report.html")
