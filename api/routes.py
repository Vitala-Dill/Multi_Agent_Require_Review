"""接口：上传需求文档、后台启动评审、查询会话历史、导出报告。"""

import logging
import os
import uuid

import requests
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from agent.agent_service import run_review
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
    save_review_result,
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
        default=2,
        strict=True,
        ge=1,
        le=2,
        description="辩论轮数，1-2（最多两轮辩论）",
    )


def _safe_error_detail(exc: RuntimeError) -> str:
    """回传项目自身的中文异常信息，并抹掉可能出现的 API Key。"""
    detail = str(exc).strip() or "评审失败，请稍后重试"
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if api_key:
        detail = detail.replace(api_key, "***")
    return detail


def _cleanup_failed_session(session_id: str) -> None:
    """清理半成品并标记失败；清理本身的异常不得覆盖原始 502。"""
    try:
        clear_session_results(session_id)
    except Exception:
        logger.exception("清理会话 %s 的残留结果失败", session_id)
    try:
        mark_session_failed(session_id)
    except Exception:
        logger.exception("将会话 %s 标记为 failed 失败", session_id)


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


@router.post("/review/{session_id}")
def start_review(
    session_id: str,
    payload: ReviewRequest | None = None,
):
    """同步执行一次评审；抢占成功后才调用模型，失败清理后返回 502。"""
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    document = get_document(session_id)
    if not document or not str(document.get("content") or "").strip():
        raise HTTPException(status_code=400, detail="会话缺少需求文档")

    rounds = payload.rounds if payload else 2
    # 原子抢占：并发请求中只有一个能把 pending/failed 改成 running。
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

    # 模型调用期间不持有数据库连接；结果统一在成功后一次性写入。
    try:
        result = run_review(document["content"], rounds=rounds)
    except requests.RequestException:
        _cleanup_failed_session(session_id)
        raise HTTPException(
            status_code=502,
            detail="模型调用失败，请检查网络或 API 配置后重试",
        ) from None
    except RuntimeError as exc:
        _cleanup_failed_session(session_id)
        raise HTTPException(
            status_code=502, detail=_safe_error_detail(exc)
        ) from None
    except Exception:
        logger.exception("会话 %s 评审失败", session_id)
        _cleanup_failed_session(session_id)
        raise HTTPException(
            status_code=502, detail="评审失败，请稍后重试"
        ) from None

    try:
        save_review_result(session_id, result)
    except Exception:
        logger.exception("会话 %s 评审结果保存失败", session_id)
        _cleanup_failed_session(session_id)
        raise HTTPException(
            status_code=502, detail="评审结果保存失败，请重试"
        ) from None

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
    """返回会话列表，包含状态与当前结论。"""
    return {"sessions": list_sessions()}


@router.get("/sessions/{session_id}")
def get_session_detail(session_id: str):
    """返回一次评审会的完整过程；旧会话没有票数时返回空数组。"""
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
