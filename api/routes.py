"""接口：上传需求文档、启动评审、查询会话历史、导出报告。"""

import os
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from agent.agent_service import run_review_session
from database import (
    clear_session_results,
    create_session,
    get_document,
    get_messages,
    get_session,
    get_votes,
    list_sessions,
    set_session_rounds,
    update_session_status,
)

router = APIRouter(prefix="/api", tags=["review"])

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
ALLOWED_SUFFIXES = {".md", ".markdown", ".txt"}


class ReviewRequest(BaseModel):
    rounds: int = Field(
        default=2, ge=1, le=2, description="辩论轮数，1-2（最多两轮辩论）"
    )


@router.post("/upload")
async def upload_requirement(file: UploadFile = File(...)):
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

    session_id = uuid.uuid4().hex
    title = os.path.splitext(filename)[0]
    create_session(session_id, title, filename, content)

    return {
        "session_id": session_id,
        "title": title,
        "file_name": filename,
        "status": "pending",
    }


@router.post("/review/{session_id}")
def start_review(session_id: str, payload: ReviewRequest | None = None):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if session["status"] == "running":
        raise HTTPException(status_code=409, detail="该会话正在评审中")
    if session["status"] == "done":
        raise HTTPException(status_code=409, detail="该会话已完成评审，请重新上传文档")

    document = get_document(session_id)
    if not document:
        raise HTTPException(status_code=400, detail="会话缺少需求文档")

    rounds = payload.rounds if payload else 2
    update_session_status(session_id, "running")
    set_session_rounds(session_id, rounds)
    try:
        result = run_review_session(session_id, rounds=rounds)
    except RuntimeError as exc:
        clear_session_results(session_id)
        update_session_status(session_id, "failed")
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception:
        clear_session_results(session_id)
        update_session_status(session_id, "failed")
        raise

    return {
        "session_id": session_id,
        "status": "done",
        "verdict": result["verdict"],
        "messages": result["messages"],
        "votes": result["votes"],
        "report": result["report"],
    }


@router.get("/sessions")
def get_sessions():
    return {"sessions": list_sessions()}


@router.get("/sessions/{session_id}")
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


@router.get("/sessions/{session_id}/export", response_class=PlainTextResponse)
def export_report(session_id: str):
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if not session.get("final_report"):
        raise HTTPException(status_code=400, detail="该会话尚未生成评审报告")

    lines = [
        f"# 需求评审报告：{session['title']}",
        "",
        f"- 会话 ID：{session['id']}",
        f"- 源文件：{session['file_name']}",
        f"- 创建时间：{session['created_at']}",
        "",
        "## 最终报告",
        "",
        session["final_report"],
        "",
        "## 评审记录",
        "",
    ]
    for item in get_messages(session_id):
        lines.append(f"### 第 {item['round']} 轮 · {item['agent_name']}")
        lines.append("")
        lines.append(item["content"])
        lines.append("")

    response = PlainTextResponse(
        content="\n".join(lines), media_type="text/markdown; charset=utf-8"
    )
    response.headers["Content-Disposition"] = (
        f'attachment; filename="review_{session_id}.md"'
    )
    return response
