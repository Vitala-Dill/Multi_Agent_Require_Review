"""静态前端资源冒烟测试。"""

import re
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"


def test_index_returns_200_and_chinese_title(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "多智能体需求评审系统" in response.text


def test_index_references_styles_and_script(client):
    text = client.get("/").text
    assert "/static/styles.css" in text
    assert "/static/app.js" in text
    assert re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text, re.IGNORECASE) is None


def test_index_has_both_views(client):
    text = client.get("/").text
    assert 'id="view-list"' in text
    assert 'id="view-meeting"' in text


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


def test_index_has_no_inline_event_handlers(client):
    text = client.get("/").text
    assert re.search(r"\son[a-z]+\s*=", text, re.IGNORECASE) is None


def test_round_tabs_use_chinese_ordinals():
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    assert '"第一轮"' in source
    assert '"第二轮"' in source
