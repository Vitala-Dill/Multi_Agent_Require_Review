"""静态前端资源与页面路由冒烟测试。"""

import re
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


def test_index_returns_200_and_brand(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "需求评审会" in response.text
    assert "多智能体需求评审系统" in response.text


def test_index_references_styles_and_script(client):
    text = client.get("/").text
    assert "/static/styles.css" in text
    assert "/static/app.js" in text
    assert re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text, re.IGNORECASE) is None


def test_index_contains_home_sections(client):
    text = client.get("/").text
    assert 'id="upload-zone"' in text
    assert 'id="ledger-body"' in text
    assert 'id="last-record"' in text


def test_meeting_and_report_pages_return_200(client):
    for path, marker in (
        ("/meeting.html", 'id="meeting-content"'),
        ("/report.html", 'id="report-sheet"'),
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert marker in response.text
        assert "/static/styles.css" in response.text
        assert "/static/app.js" in response.text


def test_static_assets_return_200_with_expected_mime(client):
    css = client.get("/static/styles.css")
    js = client.get("/static/app.js")

    assert css.status_code == 200
    assert css.headers["content-type"].startswith("text/css")
    assert js.status_code == 200
    assert js.headers["content-type"].split(";")[0].strip() in {
        "text/javascript",
        "application/javascript",
    }


def test_ui_responses_disable_cache(client):
    for path in ("/", "/meeting.html", "/report.html", "/static/app.js"):
        response = client.get(path)
        assert response.headers.get("cache-control") == "no-store"


def test_pages_have_no_inline_event_handlers(client):
    for path in ("/", "/meeting.html", "/report.html"):
        text = client.get(path).text
        assert re.search(r"\son[a-z]+\s*=", text, re.IGNORECASE) is None


def test_app_js_avoids_dangerous_rendering():
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for forbidden in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
    ):
        assert forbidden not in source


def test_app_js_uses_real_api_endpoints():
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for endpoint in (
        "/api/upload",
        "/api/sessions",
        "/api/review/",
    ):
        assert endpoint in source
    assert "FormData" in source
    assert "window.REVIEW_DATA" not in source


def test_app_js_uses_streaming_review():
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for marker in (
        "/stream",
        "text/event-stream",
        "getReader",
        "TextDecoder",
        "agent_start",
        '"delta"',
        '"message"',
        '"report_delta"',
        '"report_reset"',
        "live-phase",
        "live-report",
    ):
        assert marker in source
    assert "正在阅读全部发言" in source
    assert "投票 JSON 暂不展示" in source


def test_round_tabs_use_chinese_ordinals():
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert '"第一轮"' in source
    assert '"第二轮"' in source


def _function_body(source, start_marker, end_marker):
    return source[source.index(start_marker):source.index(end_marker)]


def test_upload_redirects_to_meeting_page():
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    upload_body = _function_body(source, "function initUpload", "/* ---------- 会议页")
    assert "/api/upload" in upload_body
    assert "/meeting.html?id=" in upload_body
    assert "session_id" in upload_body


def test_meeting_not_found_renders_back_link():
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "找不到这场评审" in source
    assert "返回评审记录" in source


def test_report_page_handles_missing_report():
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "报告尚未生成" in source
    assert "final_report" in source
