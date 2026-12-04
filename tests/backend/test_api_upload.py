"""接口层：上传校验与正文字符上限。"""

import pytest

from src import database
from src.api.routes import max_doc_chars

DEFAULT_LIMIT = 30000
TWO_MB = 2 * 1024 * 1024


def _upload(client, name: str, data: bytes, content_type: str = "text/plain"):
    return client.post("/api/upload", files={"file": (name, data, content_type)})


def test_upload_valid_markdown_creates_pending_session(client):
    text = "# 需求\n\n正文内容"

    response = _upload(client, "req.md", text.encode("utf-8"), "text/markdown")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "pending"
    assert body["title"] == "req"
    assert body["file_name"] == "req.md"
    assert body["session_id"]

    session = database.get_session(body["session_id"])
    assert session is not None
    assert session["status"] == "pending"
    assert database.get_document(body["session_id"])["content"] == text


@pytest.mark.parametrize("name", ["req.markdown", "req.txt"])
def test_upload_accepts_markdown_and_txt(client, name):
    response = _upload(client, name, "正文".encode("utf-8"))

    assert response.status_code == 200
    assert response.json()["file_name"] == name


def test_upload_rejects_pdf(client):
    response = _upload(client, "req.pdf", b"%PDF-1.4")

    assert response.status_code == 400
    assert "仅支持" in response.json()["detail"]
    assert database.list_sessions() == []


def test_upload_rejects_oversize(client):
    response = _upload(client, "big.txt", b"a" * (TWO_MB + 1))

    assert response.status_code == 400
    assert "2MB" in response.json()["detail"]


def test_upload_rejects_non_utf8(client):
    response = _upload(client, "bad.txt", b"\xff\xfe\xfa")

    assert response.status_code == 400
    assert "UTF-8" in response.json()["detail"]


def test_upload_rejects_empty(client):
    response = _upload(client, "empty.txt", b" \n\t\r")

    assert response.status_code == 400
    assert "为空" in response.json()["detail"]


def test_upload_rejects_over_char_limit(client):
    text = "中" * (DEFAULT_LIMIT + 1)

    response = _upload(client, "long.txt", text.encode("utf-8"))

    assert response.status_code == 400
    assert str(DEFAULT_LIMIT) in response.json()["detail"]
    assert database.list_sessions() == []


def test_upload_accepts_exactly_limit(client):
    text = "中" * DEFAULT_LIMIT

    response = _upload(client, "exact.txt", text.encode("utf-8"))

    assert response.status_code == 200
    body = response.json()
    assert database.get_document(body["session_id"])["content"] == text


def test_upload_uses_configured_char_limit(client, monkeypatch):
    monkeypatch.setenv("MAX_DOC_CHARS", "100")
    assert max_doc_chars() == 100

    response = _upload(client, "limit.txt", ("a" * 101).encode("utf-8"))

    assert response.status_code == 400
    assert "100" in response.json()["detail"]

    for value in ("abc", "", "0", "-1"):
        monkeypatch.setenv("MAX_DOC_CHARS", value)
        assert max_doc_chars() == DEFAULT_LIMIT


def test_upload_strips_path_components(client):
    response = _upload(client, "../../evil.md", "正文".encode("utf-8"))

    assert response.status_code == 200
    body = response.json()
    assert body["file_name"] == "evil.md"
    assert body["title"] == "evil"
    assert database.get_session(body["session_id"])["file_name"] == "evil.md"
