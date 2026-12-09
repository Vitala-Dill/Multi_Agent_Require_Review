"""接口：上传需求文档、同步/流式启动评审、查询会话历史、导出报告。"""

import json
import logging
import os
import queue
import threading
import uuid

import requests
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from src.agent.agent_service import VOTES_MARKER, run_review
from src.agent.prompts import AGENTS
from src.database import (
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
from src.reporting import build_export_markdown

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


def _claim_review(session_id: str, rounds: int) -> dict:
    """校验会话与文档并原子抢占；失败时抛出对应 HTTP 异常。"""
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    document = get_document(session_id)
    if not document or not str(document.get("content") or "").strip():
        raise HTTPException(status_code=400, detail="会话缺少需求文档")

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
    return document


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
    rounds = payload.rounds if payload else 2
    document = _claim_review(session_id, rounds)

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


def _sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


class _LiveTokenStreamer:
    """把模型 token 合并为 delta 事件，并在角色切换时推送 agent_start。"""

    def __init__(self, emit):
        self.emit = emit
        self.agent = None
        self.stage = None
        self.round = None
        self.buffer: list[str] = []
        self.report_buffer = ""
        self.report_done = False

    def start(self, agent_key: str, stage: str) -> None:
        self.flush()
        self.agent = agent_key
        self.stage = stage
        if stage in ("round1", "round2"):
            self.round = 1 if stage == "round1" else 2
            self.emit(
                "agent_start",
                {
                    "agent": agent_key,
                    "agent_name": AGENTS[agent_key]["name"],
                    "stage": stage,
                    "round": self.round,
                },
            )
        else:
            self.round = None
            # 新一轮主席汇总开始时清空上一次的报告片段；校验失败重试也复用此处。
            self.report_buffer = ""
            self.report_done = False
            self.emit("report_reset", {})
            self.emit("phase", {"phase": "report", "agent": agent_key})

    def token(self, agent_key: str, stage: str, text: str) -> None:
        if stage not in ("round1", "round2"):
            self.report_token(text)
            return
        if agent_key != self.agent or stage != self.stage:
            self.start(agent_key, stage)
        self.buffer.append(text)
        if sum(len(item) for item in self.buffer) >= 24:
            self.flush()

    def report_token(self, text: str) -> None:
        """只推送投票标记之前的报告正文；标记可能被拆在多个 token 中。"""
        if self.report_done:
            return
        self.report_buffer += text
        marker_index = self.report_buffer.find(VOTES_MARKER)
        if marker_index != -1:
            safe = self.report_buffer[:marker_index]
            self.report_buffer = ""
            self.report_done = True
            if safe:
                self.emit("report_delta", {"text": safe})
            return
        hold = len(VOTES_MARKER) - 1
        if len(self.report_buffer) > hold:
            safe = self.report_buffer[:-hold]
            self.report_buffer = self.report_buffer[-hold:]
            if safe:
                self.emit("report_delta", {"text": safe})

    def flush(self) -> None:
        if not self.buffer:
            return
        text = "".join(self.buffer)
        self.buffer.clear()
        if self.agent and self.round:
            self.emit(
                "delta",
                {
                    "agent": self.agent,
                    "stage": self.stage,
                    "round": self.round,
                    "text": text,
                },
            )

    def message(self, item: dict) -> None:
        self.flush()
        self.emit("message", item)


@router.post("/review/{session_id}/stream")
def stream_review(
    session_id: str,
    payload: ReviewRequest | None = None,
):
    """SSE 流式评审：先推送四位评审的 token，最后推送投票、报告与结论。"""
    rounds = payload.rounds if payload else 2
    document = _claim_review(session_id, rounds)
    events: queue.Queue = queue.Queue()

    def emit(event, data) -> None:
        events.put((event, data))

    def worker() -> None:
        streamer = _LiveTokenStreamer(emit)
        try:
            result = run_review(
                document["content"],
                rounds=rounds,
                on_message=streamer.message,
                on_start=streamer.start,
                on_token=streamer.token,
            )
            save_review_result(session_id, result)
            emit(
                "done",
                {
                    "session_id": session_id,
                    "status": "done",
                    "verdict": result["verdict"],
                    "messages": result["messages"],
                    "votes": result["votes"],
                    "report": result["report"],
                },
            )
        except requests.RequestException:
            _cleanup_failed_session(session_id)
            emit("error", {"detail": "模型调用失败，请检查网络或 API 配置后重试"})
        except RuntimeError as exc:
            _cleanup_failed_session(session_id)
            emit("error", {"detail": _safe_error_detail(exc)})
        except Exception:
            logger.exception("会话 %s 流式评审失败", session_id)
            _cleanup_failed_session(session_id)
            emit("error", {"detail": "评审失败，请稍后重试"})
        finally:
            emit(None, None)

    threading.Thread(
        target=worker, daemon=True, name=f"review-{session_id}"
    ).start()

    def event_stream():
        while True:
            try:
                event, data = events.get(timeout=15)
            except queue.Empty:
                yield ": ping\n\n"
                continue
            if event is None:
                break
            yield _sse_event(event, data)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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
    "/sessions/{session_id}/export",
    response_class=PlainTextResponse,
)
def export_report(session_id: str):
    """导出统一报告；章节组装全部交给 reporting.build_export_markdown。"""
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    if not session.get("final_report"):
        raise HTTPException(status_code=400, detail="该会话尚未生成评审报告")

    content = build_export_markdown(
        session,
        get_messages(session_id),
        get_votes(session_id),
    )
    response = PlainTextResponse(
        content=content, media_type="text/markdown; charset=utf-8"
    )
    response.headers["Content-Disposition"] = (
        f'attachment; filename="review_{session_id}.md"'
    )
    return response
