"""多智能体需求评审系统冒烟测试。

真实启动 uvicorn 子进程，并把 ANTHROPIC_BASE_URL 指向本地
Anthropic 兼容桩服务，从而在不消耗真实模型额度的前提下验证
“上传 → 评审 → 投票/结论 → 导出”的完整链路。

运行：
    python tests/smoking_test/smoke_test.py

结果写入 tests/smoking_test/smoke_result.json，供报告引用。
"""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
RESULT_PATH = Path(__file__).resolve().parent / "smoke_result.json"

HTTP = requests.Session()
HTTP.trust_env = False

RESULTS: list[dict] = []
_STARTED_AT = time.time()


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def record(case_id: str, name: str, passed: bool, detail: str, expected: str = "") -> None:
    RESULTS.append(
        {
            "id": case_id,
            "name": name,
            "passed": passed,
            "expected": expected,
            "detail": detail,
        }
    )
    mark = "PASS" if passed else "FAIL"
    print(f"[{mark}] {case_id} {name} :: {detail}")


def check(case_id: str, name: str, condition: bool, detail: str, expected: str = "") -> bool:
    record(case_id, name, bool(condition), detail, expected)
    return bool(condition)


# ---------------------------------------------------------------------------
# 本地 Anthropic 兼容桩服务
# ---------------------------------------------------------------------------

REVIEWER_TEXTS = {
    "UX 设计师": (
        "【用户体验设计师·冒烟发言】总体判断：主流程完整。\n"
        "主要问题：空状态与失败反馈未定义。\n"
        "修改建议：补充加载、空、失败三类界面状态。\n待确认问题：无障碍要求。"
    ),
    "产品经理": (
        "【产品经理·冒烟发言】总体判断：需求具备进入开发的条件。\n"
        "主要问题：目标用户与验收标准仍需细化。\n"
        "修改建议：补充核心链路的量化指标。\n待确认问题：优先级排序由谁确认。"
    ),
    "系统架构师": (
        "【系统架构师·冒烟发言】总体判断：技术方案基本可行。\n"
        "主要问题：容量与第三方依赖缺少评估。\n"
        "修改建议：补充并发量与降级方案。\n待确认问题：部署环境规格。"
    ),
    "测试工程师": (
        "【测试工程师·冒烟发言】总体判断：可以进入测试设计阶段。\n"
        "主要问题：边界值与异常流程描述不足。\n"
        "修改建议：为每个功能补充可验证的验收条件。\n待确认问题：兼容性范围。"
    ),
    "用户体验设计师": (
        "【用户体验设计师·冒烟发言】总体判断：主流程完整。\n"
        "主要问题：空状态与失败反馈未定义。\n"
        "修改建议：补充加载、空、失败三类界面状态。\n待确认问题：无障碍要求。"
    ),
}

MODERATOR_OUTPUT = """## 评审概述

本次冒烟评审基于桩模型输出，四位评审均已完成陈述与辩论，整体需求可进入下一阶段。

## 主要风险清单

1. 产品风险：验收标准缺少量化指标（产品经理提出）。
2. 架构风险：容量与第三方依赖未评估（系统架构师提出）。
3. 测试风险：边界值与异常流程描述不足（测试工程师提出）。
4. 体验风险：空状态与失败反馈未定义（用户体验设计师提出）。

## 优化建议清单

1. 补充核心链路的量化验收指标。
2. 增加并发容量评估与降级方案。
3. 为每个功能补充可验证的验收条件。
4. 补充加载、空、失败三类界面状态。

## 投票汇总

| 专家 | 投票 | 理由 |
| --- | --- | --- |
| 产品经理 | 通过 | 需求目标与范围清晰，可进入设计阶段 |
| 系统架构师 | 有条件通过 | 需要补充容量与第三方依赖评估 |
| 测试工程师 | 通过 | 验收标准基本可测，边界需补齐 |
| 用户体验设计师 | 通过 | 主流程完整，异常态需补充 |

<!--VOTES_JSON-->
{"votes": [
  {"agent": "product", "vote": "通过", "reason": "需求目标与范围清晰，可进入设计阶段"},
  {"agent": "architect", "vote": "有条件通过", "reason": "需要补充容量与第三方依赖评估"},
  {"agent": "tester", "vote": "通过", "reason": "验收标准基本可测，边界需补齐"},
  {"agent": "ux", "vote": "通过", "reason": "主流程完整，异常态需补充"}
]}
"""

BAD_MODERATOR_OUTPUT = "这是一次缺少投票标记与四段结构的无效主席输出。"


class StubState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.delay = 0.0
        self.fail_moderator = False
        self.bad_moderator_remaining = 0
        self.requests: list[dict] = []

    def reset(self) -> None:
        with self.lock:
            self.delay = 0.0
            self.fail_moderator = False
            self.bad_moderator_remaining = 0
            self.requests.clear()

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "requests": list(self.requests),
                "delay": self.delay,
                "fail_moderator": self.fail_moderator,
                "bad_moderator_remaining": self.bad_moderator_remaining,
            }


class StubHandler(BaseHTTPRequestHandler):
    state: StubState

    def log_message(self, *_args) -> None:  # 静默桩服务日志
        return

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/v1/messages":
            self._send(404, {"error": "not found"})
            return

        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send(400, {"error": "bad json"})
            return

        system_prompt = str(payload.get("system") or "")
        is_moderator = "评审主席" in system_prompt
        role = "moderator" if is_moderator else "reviewer"
        for name in REVIEWER_TEXTS:
            if name in system_prompt:
                role = name
                break

        with self.state.lock:
            self.state.requests.append(
                {
                    "role": role,
                    "model": payload.get("model"),
                    "thinking": payload.get("thinking"),
                    "has_api_key": bool(self.headers.get("x-api-key")),
                    "has_bearer": bool(self.headers.get("Authorization")),
                    "max_tokens": payload.get("max_tokens"),
                }
            )
            delay = self.state.delay
            fail_moderator = self.state.fail_moderator and is_moderator
            bad = False
            if is_moderator and not fail_moderator and self.state.bad_moderator_remaining > 0:
                self.state.bad_moderator_remaining -= 1
                bad = True

        if delay:
            time.sleep(delay)

        if fail_moderator:
            self._send(500, {"error": {"message": "stub moderator failure"}})
            return

        if is_moderator:
            text = BAD_MODERATOR_OUTPUT if bad else MODERATOR_OUTPUT
        else:
            text = REVIEWER_TEXTS.get(role, "【未知角色·冒烟发言】占位内容。")

        self._send(
            200,
            {
                "id": "msg_stub",
                "type": "message",
                "role": "assistant",
                "model": payload.get("model"),
                "content": [{"type": "text", "text": text}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 120, "output_tokens": 240},
            },
        )

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class StubServer:
    def __init__(self) -> None:
        self.state = StubState()
        handler = type("BoundStubHandler", (StubHandler,), {"state": self.state})
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


# ---------------------------------------------------------------------------
# uvicorn 子进程管理
# ---------------------------------------------------------------------------


class AppServer:
    def __init__(self, stub: StubServer, tag: str, overrides: dict | None = None):
        self.stub = stub
        self.tag = tag
        self.port = free_port()
        self.tmpdir = tempfile.TemporaryDirectory(
            prefix=f"review_smoke_{tag}_", ignore_cleanup_errors=True
        )
        self.db_path = Path(self.tmpdir.name) / "review.db"
        self.log_path = Path(self.tmpdir.name) / "app.log"
        self._log_file = None
        self.proc: subprocess.Popen | None = None
        self.overrides = overrides or {}

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        env = os.environ.copy()
        env.update(
            {
                "DB_PATH": str(self.db_path),
                "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{self.stub.port}",
                "ANTHROPIC_API_KEY": "smoke-test-key",
                "CLAUDE_MODEL": "smoke-stub-model",
                "CLAUDE_MAX_TOKENS": "8192",
                "CLAUDE_TIMEOUT": "30",
                "REVIEW_TIMEOUT": "60",
                "MAX_MODEL_CALLS": "10",
                "MODEL_THINKING": "disabled",
                "LOG_LEVEL": "INFO",
                "PYTHONUTF8": "1",
                "PYTHONIOENCODING": "utf-8",
                "NO_PROXY": "127.0.0.1,localhost",
                "no_proxy": "127.0.0.1,localhost",
            }
        )
        env.update(self.overrides)
        self._log_file = open(self.log_path, "w", encoding="utf-8", errors="replace")
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "src.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--log-level",
                "info",
            ],
            cwd=str(ROOT),
            env=env,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 40
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"应用进程提前退出（{self.tag}）：\n{self.log_text()[-3000:]}"
                )
            try:
                response = HTTP.get(f"{self.base}/api/sessions", timeout=1)
                if response.status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(0.2)
        raise RuntimeError(f"应用启动超时（{self.tag}）：\n{self.log_text()[-3000:]}")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        if self._log_file:
            self._log_file.close()
            self._log_file = None
        self.tmpdir.cleanup()

    def log_text(self) -> str:
        if not self.log_path.exists():
            return ""
        return self.log_path.read_text(encoding="utf-8", errors="replace")

    # -- API 便捷方法 -------------------------------------------------------

    def upload(self, name: str = "需求.md", content: str = "这是一个冒烟测试需求文档。\n") -> requests.Response:
        return HTTP.post(
            f"{self.base}/api/upload",
            files={"file": (name, content.encode("utf-8"), "text/markdown")},
            timeout=20,
        )

    def review(self, session_id: str, payload: dict | None = None) -> requests.Response:
        kwargs = {"timeout": 120}
        if payload is not None:
            kwargs["json"] = payload
        return HTTP.post(f"{self.base}/api/review/{session_id}", **kwargs)


# ---------------------------------------------------------------------------
# 用例
# ---------------------------------------------------------------------------


def case_startup(app: AppServer) -> None:
    response = HTTP.get(app.base + "/", timeout=10)
    body = response.text
    check(
        "S01",
        "首页可访问且返回前端页面",
        response.status_code == 200 and "多智能体需求评审系统" in body,
        f"HTTP {response.status_code}，长度 {len(body)}",
    )

    js = HTTP.get(app.base + "/static/app.js", timeout=10)
    check(
        "S02",
        "静态 JS 可访问且 MIME 为 JavaScript",
        js.status_code == 200 and "javascript" in js.headers.get("content-type", "").lower(),
        f"HTTP {js.status_code}，Content-Type={js.headers.get('content-type')}",
    )

    css = HTTP.get(app.base + "/static/styles.css", timeout=10)
    check(
        "S03",
        "静态 CSS 可访问",
        css.status_code == 200 and "text/css" in css.headers.get("content-type", "").lower(),
        f"HTTP {css.status_code}，Content-Type={css.headers.get('content-type')}",
    )

    for path, cid, name in (
        ("/docs", "S04", "Swagger 文档可访问"),
        ("/openapi.json", "S05", "OpenAPI 描述可访问"),
    ):
        response = HTTP.get(app.base + path, timeout=10)
        check(cid, name, response.status_code == 200, f"HTTP {response.status_code}")

    schema = HTTP.get(app.base + "/openapi.json", timeout=10).json()
    paths = schema.get("paths", {})
    expected_paths = {
        "/api/upload",
        "/api/review/{session_id}",
        "/api/sessions",
        "/api/sessions/{session_id}",
        "/api/sessions/{session_id}/export",
    }
    check(
        "S06",
        "OpenAPI 暴露全部 5 个业务接口",
        expected_paths.issubset(paths),
        f"实际 {len(paths)} 个路径：{sorted(paths)}",
    )


def case_upload_validation(app: AppServer) -> str | None:
    empty = app.upload("空文档.txt", "   \n\t  ")
    check(
        "U01",
        "空内容文档被拒绝",
        empty.status_code == 400 and "为空" in empty.text,
        f"HTTP {empty.status_code}，{empty.text[:120]}",
    )

    bad_ext = HTTP.post(
        f"{app.base}/api/upload",
        files={"file": ("需求.pdf", b"%PDF-1.4", "application/pdf")},
        timeout=20,
    )
    check(
        "U02",
        "非白名单扩展名被拒绝",
        bad_ext.status_code == 400 and "仅支持" in bad_ext.text,
        f"HTTP {bad_ext.status_code}，{bad_ext.text[:120]}",
    )

    bad_utf8 = HTTP.post(
        f"{app.base}/api/upload",
        files={"file": ("乱码.md", b"\xff\xfe\x00\x01", "text/markdown")},
        timeout=20,
    )
    check(
        "U03",
        "非 UTF-8 编码被拒绝",
        bad_utf8.status_code == 400 and "UTF-8" in bad_utf8.text,
        f"HTTP {bad_utf8.status_code}，{bad_utf8.text[:120]}",
    )

    too_big = HTTP.post(
        f"{app.base}/api/upload",
        files={"file": ("超大.txt", b"a" * (2 * 1024 * 1024 + 1), "text/plain")},
        timeout=30,
    )
    check(
        "U04",
        "超过 2MB 的文件被拒绝",
        too_big.status_code == 400 and "2MB" in too_big.text,
        f"HTTP {too_big.status_code}，{too_big.text[:120]}",
    )

    too_long = app.upload("超长.md", "中" * 30001)
    check(
        "U05",
        "超过 30000 字符的正文被拒绝",
        too_long.status_code == 400 and "30000" in too_long.text,
        f"HTTP {too_long.status_code}，{too_long.text[:120]}",
    )

    ok = app.upload("冒烟需求.md", "# 冒烟需求\n\n用户登录后可以查看订单列表。\n")
    data = ok.json() if ok.status_code == 200 else {}
    check(
        "U06",
        "合法 Markdown 上传成功并创建 pending 会话",
        ok.status_code == 200
        and data.get("status") == "pending"
        and len(data.get("session_id", "")) == 32,
        f"HTTP {ok.status_code}，session_id={data.get('session_id')}",
    )
    return data.get("session_id")


def case_invalid_rounds(app: AppServer, session_id: str) -> None:
    cases = [
        ("R01", {"rounds": 3}, "rounds=3"),
        ("R02", {"rounds": 0}, "rounds=0"),
        ("R03", {"rounds": "2"}, "rounds 字符串"),
        ("R04", {"rounds": True}, "rounds 布尔值"),
        ("R05", {"rounds": 2.5}, "rounds 浮点数"),
        ("R06", {"rounds": None}, "rounds=null"),
    ]
    for cid, payload, label in cases:
        response = app.review(session_id, payload)
        check(
            cid,
            f"{label} 被拒绝",
            response.status_code == 400 and "rounds" in response.text,
            f"HTTP {response.status_code}，{response.text[:120]}",
        )


def case_review_round1(app: AppServer, session_id: str) -> None:
    before = len(app.stub.state.snapshot()["requests"])
    response = app.review(session_id, {"rounds": 1})
    after = len(app.stub.state.snapshot()["requests"])
    ok = response.status_code == 200
    data = response.json() if ok else {}
    messages = data.get("messages") or []
    votes = data.get("votes") or []
    report = data.get("report") or ""
    agents = [item.get("agent") for item in messages]
    rounds = [item.get("round") for item in messages]

    check(
        "E01",
        "1 轮评审返回 200 且状态为 done",
        ok and data.get("status") == "done",
        f"HTTP {response.status_code}，status={data.get('status')}",
    )
    check(
        "E02",
        "1 轮评审产生 4 条按固定顺序的第一轮发言",
        len(messages) == 4
        and agents == ["product", "architect", "tester", "ux"]
        and rounds == [1, 1, 1, 1],
        f"messages={len(messages)}，agents={agents}，rounds={rounds}",
    )
    check(
        "E03",
        "返回 4 张按固定角色顺序的投票",
        [item.get("agent") for item in votes] == ["product", "architect", "tester", "ux"],
        f"votes={[item.get('agent') for item in votes]}",
    )
    check(
        "E04",
        "程序按票型计算结论为“有条件通过”",
        data.get("verdict") == "有条件通过",
        f"verdict={data.get('verdict')}",
    )
    for section in ("评审概述", "主要风险清单", "优化建议清单", "投票汇总", "评审最终结论"):
        check(
            f"E05-{section}",
            f"报告包含章节“{section}”",
            section in report,
            f"包含={section in report}",
        )
    check(
        "E06",
        "接口返回的报告已剥离投票 JSON 标记",
        "<!--VOTES_JSON-->" not in report and '"votes"' not in report,
        "未发现标记与 JSON 字段",
    )
    check(
        "E07",
        "1 轮评审共调用模型 5 次（4 评审 + 1 主席）",
        after - before == 5,
        f"桩服务收到 {after - before} 次请求",
    )
    requests_seen = app.stub.state.snapshot()["requests"][-5:]
    check(
        "E08",
        "模型请求携带鉴权头、模型名与 thinking=disabled",
        all(
            item["has_api_key"]
            and item["has_bearer"]
            and item["model"] == "smoke-stub-model"
            and item["thinking"] == {"type": "disabled"}
            for item in requests_seen
        ),
        f"最近 5 次请求：{json.dumps(requests_seen, ensure_ascii=False)}",
    )


def case_detail_and_export(app: AppServer, session_id: str) -> None:
    detail = HTTP.get(f"{app.base}/api/sessions/{session_id}", timeout=20)
    data = detail.json() if detail.status_code == 200 else {}
    session = data.get("session") or {}
    check(
        "D01",
        "详情接口返回 done 会话、文档、4 条发言与 4 张票",
        detail.status_code == 200
        and session.get("status") == "done"
        and bool(data.get("document"))
        and len(data.get("messages") or []) == 4
        and len(data.get("votes") or []) == 4,
        f"HTTP {detail.status_code}，status={session.get('status')}，"
        f"messages={len(data.get('messages') or [])}，votes={len(data.get('votes') or [])}",
    )
    check(
        "D02",
        "详情会话包含 verdict 与 final_report",
        bool(session.get("verdict")) and bool(session.get("final_report")),
        f"verdict={session.get('verdict')}，final_report_len={len(session.get('final_report') or '')}",
    )

    listing = HTTP.get(f"{app.base}/api/sessions", timeout=20)
    sessions = (listing.json() or {}).get("sessions") or []
    target = next((item for item in sessions if item.get("id") == session_id), None)
    check(
        "D03",
        "列表接口包含该会话且带结论",
        listing.status_code == 200 and target and target.get("verdict") == "有条件通过",
        f"HTTP {listing.status_code}，verdict={target.get('verdict') if target else None}",
    )

    export = HTTP.get(f"{app.base}/api/sessions/{session_id}/export", timeout=20)
    body = export.text
    check(
        "D04",
        "导出接口返回 Markdown 附件",
        export.status_code == 200
        and "text/markdown" in export.headers.get("content-type", "")
        and "attachment" in export.headers.get("content-disposition", ""),
        f"HTTP {export.status_code}，Content-Type={export.headers.get('content-type')}，"
        f"Disposition={export.headers.get('content-disposition')}",
    )
    for section in ("会议信息", "最终结论", "投票汇总", "各轮发言", "最终报告", "待确认事项与下一步行动"):
        check(
            f"D05-{section}",
            f"导出报告包含“{section}”章节",
            section in body,
            f"包含={section in body}",
        )
    check(
        "D06",
        "导出报告不暴露投票 JSON 标记",
        "<!--VOTES_JSON-->" not in body,
        "未发现标记",
    )


def case_round2(app: AppServer) -> None:
    upload = app.upload("两轮需求.md", "# 两轮需求\n\n支持批量导入与失败重试。\n")
    session_id = upload.json().get("session_id") if upload.status_code == 200 else None
    before = len(app.stub.state.snapshot()["requests"])
    response = app.review(session_id, {"rounds": 2})
    after = len(app.stub.state.snapshot()["requests"])
    data = response.json() if response.status_code == 200 else {}
    messages = data.get("messages") or []
    rounds = [item.get("round") for item in messages]
    check(
        "E09",
        "2 轮评审返回 8 条发言（4 陈述 + 4 辩论）",
        response.status_code == 200
        and len(messages) == 8
        and rounds.count(1) == 4
        and rounds.count(2) == 4,
        f"HTTP {response.status_code}，messages={len(messages)}，rounds={rounds}",
    )
    check(
        "E10",
        "2 轮评审共调用模型 9 次（8 评审 + 1 主席）",
        after - before == 9,
        f"桩服务收到 {after - before} 次请求",
    )


def case_conflicts(app: AppServer, session_id: str) -> None:
    again = app.review(session_id, {"rounds": 1})
    check(
        "C01",
        "已完成会话再次评审返回 409",
        again.status_code == 409 and "已完成" in again.text,
        f"HTTP {again.status_code}，{again.text[:120]}",
    )

    missing = app.review("0" * 32, {"rounds": 1})
    check(
        "C02",
        "不存在的会话返回 404",
        missing.status_code == 404 and "不存在" in missing.text,
        f"HTTP {missing.status_code}，{missing.text[:120]}",
    )

    pending = app.upload("待评审.md", "# 待评审\n\n尚未开始。\n")
    pending_id = pending.json().get("session_id") if pending.status_code == 200 else None
    export = HTTP.get(f"{app.base}/api/sessions/{pending_id}/export", timeout=20)
    check(
        "C03",
        "未生成报告的会话导出返回 400",
        export.status_code == 400 and "尚未生成" in export.text,
        f"HTTP {export.status_code}，{export.text[:120]}",
    )


def case_concurrent_claim(app: AppServer) -> None:
    upload = app.upload("并发需求.md", "# 并发需求\n\n同时发起两次评审。\n")
    session_id = upload.json().get("session_id") if upload.status_code == 200 else None
    app.stub.state.delay = 0.2
    statuses: list[int] = []
    errors: list[str] = []

    def worker() -> None:
        try:
            response = requests.post(
                f"{app.base}/api/review/{session_id}",
                json={"rounds": 1},
                timeout=120,
                proxies={"http": None, "https": None},
            )
            statuses.append(response.status_code)
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    app.stub.state.delay = 0.0

    check(
        "C04",
        "并发启动同一会话时仅一个成功，另一个返回 409",
        sorted(statuses) == [200, 409] and not errors,
        f"statuses={sorted(statuses)}，errors={errors}",
    )
    detail = HTTP.get(f"{app.base}/api/sessions/{session_id}", timeout=20).json()
    check(
        "C05",
        "并发评审后会话为 done 且仅保留 4 条发言",
        (detail.get("session") or {}).get("status") == "done"
        and len(detail.get("messages") or []) == 4,
        f"status={(detail.get('session') or {}).get('status')}，"
        f"messages={len(detail.get('messages') or [])}",
    )


def case_failure_recovery(app: AppServer) -> None:
    upload = app.upload("失败恢复.md", "# 失败恢复\n\n主席首次失败后应可重试。\n")
    session_id = upload.json().get("session_id") if upload.status_code == 200 else None

    app.stub.state.fail_moderator = True
    failed = app.review(session_id, {"rounds": 1})
    app.stub.state.fail_moderator = False
    check(
        "F01",
        "主席调用 HTTP 500 时接口返回 502",
        failed.status_code == 502,
        f"HTTP {failed.status_code}，{failed.text[:160]}",
    )
    detail = HTTP.get(f"{app.base}/api/sessions/{session_id}", timeout=20).json()
    session = detail.get("session") or {}
    check(
        "F02",
        "失败后会话标记 failed 且清理半成品",
        session.get("status") == "failed"
        and not (detail.get("messages") or [])
        and not (detail.get("votes") or []),
        f"status={session.get('status')}，messages={len(detail.get('messages') or [])}，"
        f"votes={len(detail.get('votes') or [])}",
    )
    check(
        "F03",
        "失败返回固定中文提示，不泄漏上游响应体",
        "模型" in failed.text and "stub moderator failure" not in failed.text,
        failed.text[:160],
    )

    retried = app.review(session_id, {"rounds": 1})
    check(
        "F04",
        "failed 会话可重新评审并成功",
        retried.status_code == 200 and (retried.json() or {}).get("status") == "done",
        f"HTTP {retried.status_code}",
    )


def case_report_retry(app: AppServer) -> None:
    upload = app.upload("输出重试.md", "# 输出重试\n\n主席首次输出不合法。\n")
    session_id = upload.json().get("session_id") if upload.status_code == 200 else None
    app.stub.state.bad_moderator_remaining = 1
    before = len(app.stub.state.snapshot()["requests"])
    response = app.review(session_id, {"rounds": 1})
    after = len(app.stub.state.snapshot()["requests"])
    check(
        "F05",
        "主席首次输出缺少标记时自动重试并成功",
        response.status_code == 200,
        f"HTTP {response.status_code}，{response.text[:160]}",
    )
    check(
        "F06",
        "重试后总调用次数为 6（4 评审 + 1 失败主席 + 1 重试）",
        after - before == 6,
        f"桩服务收到 {after - before} 次请求",
    )
    check(
        "F07",
        "应用日志记录 report_retry 事件",
        '"event": "report_retry"' in app.log_text(),
        "日志中存在 report_retry",
    )


def case_stuck_running(app: AppServer) -> None:
    upload = app.upload("运行中.md", "# 运行中\n\n模拟进程中断后遗留 running。\n")
    session_id = upload.json().get("session_id") if upload.status_code == 200 else None
    conn = sqlite3.connect(app.db_path)
    try:
        conn.execute("UPDATE review_session SET status = 'running' WHERE id = ?", (session_id,))
        conn.commit()
    finally:
        conn.close()
    response = app.review(session_id, {"rounds": 1})
    check(
        "F08",
        "running 状态会话被拒绝启动（409）",
        response.status_code == 409 and "正在评审" in response.text,
        f"HTTP {response.status_code}，{response.text[:120]}",
    )
    check(
        "F09",
        "系统未提供 running 会话的恢复/重置接口（风险项）",
        not any(
            path.startswith("/api/sessions") and "recover" in path
            for path in HTTP.get(app.base + "/openapi.json", timeout=10).json().get("paths", {})
        ),
        "OpenAPI 中无 recover/reset 类接口，running 只能等待或人工改库",
    )


def case_logs(app: AppServer) -> None:
    log = app.log_text()
    check(
        "O01",
        "每次模型调用输出结构化 model_call 日志",
        log.count('"event": "model_call"') >= 5,
        f"model_call 条数={log.count(chr(34) + 'event' + chr(34) + ': ' + chr(34) + 'model_call' + chr(34))}",
    )
    check(
        "O02",
        "每次评审输出 review_summary 汇总日志",
        '"event": "review_summary"' in log,
        "日志中存在 review_summary",
    )


def case_budget_limit(stub: StubServer) -> None:
    app = AppServer(stub, "budget", {"MAX_MODEL_CALLS": "3"})
    try:
        app.start()
        upload = app.upload("预算需求.md", "# 预算需求\n\n验证调用上限。\n")
        session_id = upload.json().get("session_id") if upload.status_code == 200 else None
        before = len(stub.state.snapshot()["requests"])
        response = app.review(session_id, {"rounds": 2})
        after = len(stub.state.snapshot()["requests"])
        check(
            "B01",
            "模型调用超过 MAX_MODEL_CALLS 时返回 502",
            response.status_code == 502 and "调用次数超过上限" in response.text,
            f"HTTP {response.status_code}，{response.text[:160]}",
        )
        check(
            "B02",
            "预算中止发生在第 4 次调用前（仅实际发出 3 次）",
            after - before == 3,
            f"桩服务收到 {after - before} 次请求",
        )
        detail = HTTP.get(f"{app.base}/api/sessions/{session_id}", timeout=20).json()
        check(
            "B03",
            "预算中止后会话标记 failed",
            (detail.get("session") or {}).get("status") == "failed",
            f"status={(detail.get('session') or {}).get('status')}",
        )
    finally:
        app.stop()


def case_missing_key(stub: StubServer) -> None:
    app = AppServer(stub, "nokey", {"ANTHROPIC_API_KEY": ""})
    try:
        app.start()
        upload = app.upload("缺密钥.md", "# 缺密钥\n\n验证配置错误提示。\n")
        session_id = upload.json().get("session_id") if upload.status_code == 200 else None
        response = app.review(session_id, {"rounds": 1})
        check(
            "K01",
            "缺少 API Key 时返回 502 且提示配置问题",
            response.status_code == 502 and "ANTHROPIC_API_KEY" in response.text,
            f"HTTP {response.status_code}，{response.text[:160]}",
        )
        check(
            "K02",
            "缺少 API Key 时未向模型端发出请求",
            len(stub.state.snapshot()["requests"]) == 0,
            f"桩服务收到 {len(stub.state.snapshot()['requests'])} 次请求",
        )
    finally:
        app.stop()


def case_frontend_static() -> None:
    index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    missing = []
    marker = 'const $ = (id) => document.getElementById(id);'
    check(
        "FE01",
        "app.js 通过 getElementById 获取元素（可做静态一致性检查）",
        marker in app_js,
        "存在 $ 辅助函数",
    )
    import re

    ids = sorted(set(re.findall(r'\$\("([a-zA-Z0-9_-]+)"\)', app_js)))
    for element_id in ids:
        if f'id="{element_id}"' not in index:
            missing.append(element_id)
    check(
        "FE02",
        "app.js 引用的所有元素 ID 均存在于 index.html",
        not missing,
        f"缺失 ID：{missing}" if missing else f"检查 {len(ids)} 个 ID，全部存在",
    )
    check(
        "FE03",
        "前端动态内容不使用 innerHTML（降低 XSS 风险）",
        "innerHTML" not in app_js,
        "未出现 innerHTML",
    )
    for asset in ("styles.css", "app.js"):
        check(
            f"FE04-{asset}",
            f"index.html 引用静态资源 {asset}",
            f"/static/{asset}" in index,
            f"引用={('/static/' + asset) in index}",
        )


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def main() -> int:
    stub = StubServer()
    stub.start()
    app = AppServer(stub, "main")
    try:
        app.start()
        print(f"应用已启动：{app.base}（桩服务 {stub.port}）")
        case_startup(app)
        session_id = case_upload_validation(app)
        if session_id:
            case_invalid_rounds(app, session_id)
            case_review_round1(app, session_id)
            case_detail_and_export(app, session_id)
            case_conflicts(app, session_id)
        case_round2(app)
        case_concurrent_claim(app)
        case_failure_recovery(app)
        case_report_retry(app)
        case_stuck_running(app)
        case_logs(app)
    except Exception:  # noqa: BLE001
        record("X00", "冒烟主流程异常中止", False, traceback.format_exc()[-1500:])
    finally:
        app.stop()

    stub.state.reset()
    try:
        case_frontend_static()
    except Exception:  # noqa: BLE001
        record("X01", "前端静态检查异常", False, traceback.format_exc()[-1000:])

    try:
        case_budget_limit(stub)
    except Exception:  # noqa: BLE001
        record("X02", "调用预算用例异常", False, traceback.format_exc()[-1000:])

    stub.state.reset()
    try:
        case_missing_key(stub)
    except Exception:  # noqa: BLE001
        record("X03", "缺少 API Key 用例异常", False, traceback.format_exc()[-1000:])

    stub.stop()

    passed = sum(1 for item in RESULTS if item["passed"])
    failed = len(RESULTS) - passed
    summary = {
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(_STARTED_AT)),
        "duration_seconds": round(time.time() - _STARTED_AT, 1),
        "total": len(RESULTS),
        "passed": passed,
        "failed": failed,
        "results": RESULTS,
    }
    RESULT_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n冒烟测试完成：共 {len(RESULTS)} 项，通过 {passed}，失败 {failed}；"
        f"耗时 {summary['duration_seconds']} 秒。结果：{RESULT_PATH}"
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
