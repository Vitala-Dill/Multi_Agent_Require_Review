"""接口：上传需求文档、后台启动评审、查询会话历史、导出报告。"""

import logging
import os
import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    HTTPException,
    UploadFile,
    status,
)
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from agent.agent_service import run_review_session
from database import (
    claim_session,
    clear_session_results,
    create_session,
    get_document,
    get_messages,
    get_session,
    get_votes,
    list_sessions,
    mark_session_failed,
)

router = APIRouter(prefix="/api", tags=["review"])
logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_DOC_CHARS = 30000
ALLOWED_SUFFIXES = {".md", ".markdown", ".txt"}


def max_doc_chars() -> int:
    """每次读取文档正文字符上限，非法配置或非正数回退默认值。"""
    raw = os.getenv("MAX_DOC_CHARS")
    try:
        value = int(raw) if raw is not None else DEFAULT_MAX_DOC_CHARS
    except (TypeError, ValueError):
        return DEFAULT_MAX_DOC_CHARS
    return value if value > 0 else DEFAULT_MAX_DOC_CHARS


class ReviewRequest(BaseModel):
    rounds: int = Field(
        default=2, ge=1, le=2, description="辩论轮数，1-2（最多两轮辩论）"
    )


def _run_review_job(session_id: str, rounds: int) -> None:
    """后台执行评审，失败时清理半成品并将会话标记为 failed。"""
    try:
        run_review_session(session_id, rounds=rounds)
    except Exception:
        logger.exception("会话 %s 评审失败", session_id)
        try:
            clear_session_results(session_id)
        except Exception:
            logger.exception("清理会话 %s 的残留结果失败", session_id)
        mark_session_failed(session_id)


@router.post("/upload")
async def upload_requirement(file: UploadFile = File(...)):
    # 先只保留文件名本身，避免客户端携带的路径穿越到其他目录。
    filename = os.path.basename(file.filename or "")
    suffix = os.path.splitext(filename)[1].lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise HTTPException(status_code=400, detail="仅支持 .md / .markdown / .txt 文件")

    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="文件不能超过 2MB")

    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="文件需使用 UTF-8 编码")

    if not content.strip():
        raise HTTPException(status_code=400, detail="文件内容为空")

    # 上限按解码后的字符数计算，不能使用字节数，否则中文文档会被提前拒绝。
    limit = max_doc_chars()
    if len(content) > limit:
        raise HTTPException(
            status_code=400,
            detail=f"文档正文超过 {limit} 字符上限，请拆分后重试",
        )

    session_id = uuid.uuid4().hex
    title = os.path.splitext(filename)[0]
    create_session(session_id, title, filename, content)

    return {
        "session_id": session_id,
        "title": title,
        "file_name": filename,
        "status": "pending",
    }


@router.post(
    "/review/start/{session_id}",
    status_code=status.HTTP_202_ACCEPTED,
)
def start_review(
    session_id: str,
    background_tasks: BackgroundTasks,
    payload: ReviewRequest | None = None,
):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if not get_document(session_id):
        raise HTTPException(status_code=400, detail="会话缺少需求文档")

    rounds = payload.rounds if payload else 2
    if not claim_session(session_id, rounds):
        current = get_session(session_id)
        if not current:
            raise HTTPException(status_code=404, detail="会话不存在")
        if current["status"] == "running":
            raise HTTPException(status_code=409, detail="该会话正在评审中")
        if current["status"] == "done":
            raise HTTPException(
                status_code=409, detail="该会话已完成评审，请重新上传文档"
            )
        raise HTTPException(status_code=409, detail="该会话当前不可启动评审")

    background_tasks.add_task(_run_review_job, session_id, rounds)
    return {"session_id": session_id, "status": "running", "rounds": rounds}


@router.get("/review/sessions")
def get_sessions():
    return {"sessions": list_sessions()}


@router.get("/review/session/{session_id}")
def get_session_detail(session_id: str):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    document = get_document(session_id)
    return {
        "session": session,
        "document": document["content"] if document else None,
        "messages": get_messages(session_id),
        "votes": get_votes(session_id),
    }


@router.get(
    "/review/export/{session_id}",
    response_class=PlainTextResponse,
)
def export_report(session_id: str):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if not session.get("final_report"):
        raise HTTPException(status_code=400, detail="该会话尚未生成评审报告")

    lines = [
        f"# 需求评审报告：{session['title']}",
        "",
        "## 会议信息",
        "",
        f"- 会话 ID：{session['id']}",
        f"- 源文件：{session['file_name']}",
        f"- 创建时间：{session['created_at']}",
        f"- 辩论轮数：{session['rounds']}",
        "",
        "## 最终结论",
        "",
        session.get("verdict") or "（未生成）",
        "",
        "## 投票汇总",
        "",
    ]

    votes = get_votes(session_id)
    if votes:
        lines.append("| 角色 | 投票 | 理由 |")
        lines.append("| --- | --- | --- |")
        for vote in votes:
            reason = str(vote["reason"]).replace("|", "\\|").replace("\n", " ").strip()
            lines.append(f"| {vote['agent_name']} | {vote['vote']} | {reason} |")
    else:
        lines.append("（暂无投票记录）")

    lines.extend(["", "## 各轮发言", ""])
    for item in get_messages(session_id):
        lines.append(f"### 第 {item['round']} 轮 · {item['agent_name']}")
        lines.append("")
        lines.append(item["content"])
        lines.append("")

    lines.extend(["## 最终报告", "", session["final_report"], ""])

    response = PlainTextResponse(
        content="\n".join(lines), media_type="text/markdown; charset=utf-8"
    )
    response.headers["Content-Disposition"] = (
        f'attachment; filename="review_{session_id}.md"'
    )
    return response
