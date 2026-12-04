"""模型调用成本控制与可观测性测试。"""

import json
import logging
import time

import pytest

from src.agent import agent_service


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


def _ok_payload(text="ok", input_tokens=12, output_tokens=3):
    return {
        "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }


def _capture_calls(monkeypatch):
    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers or {}
        captured["json"] = json or {}
        captured["timeout"] = timeout
        return FakeResponse(payload=_ok_payload())

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(agent_service.requests, "post", fake_post)
    return captured


def test_call_claude_sends_both_auth_headers_and_logs_usage(monkeypatch, caplog):
    captured = _capture_calls(monkeypatch)
    caplog.set_level(logging.INFO, logger="src.agent.agent_service")

    assert agent_service.call_claude("系统", "用户") == "ok"

    assert captured["headers"]["x-api-key"] == "test-key"
    assert captured["headers"]["Authorization"] == "Bearer test-key"
    assert captured["url"].endswith("/v1/messages")

    records = [
        record
        for record in caplog.records
        if '"event": "model_call"' in record.getMessage()
    ]
    assert len(records) == 1
    payload = json.loads(records[0].getMessage())
    assert payload["input_tokens"] == 12
    assert payload["output_tokens"] == 3
    assert payload["status"] == "ok"
    assert payload["elapsed_ms"] >= 0


def test_call_budget_blocks_calls_beyond_limit(monkeypatch, caplog):
    _capture_calls(monkeypatch)
    caplog.set_level(logging.WARNING, logger="agent.agent_service")

    with agent_service.call_budget(1):
        assert agent_service.call_claude("系统", "用户") == "ok"
        with pytest.raises(RuntimeError, match="调用次数超过上限"):
            agent_service.call_claude("系统", "用户")

    assert "budget_exceeded" in caplog.text


def test_call_budget_accumulates_usage(monkeypatch):
    _capture_calls(monkeypatch)

    with agent_service.call_budget(2) as budget:
        agent_service.call_claude("系统", "用户")
        agent_service.call_claude("系统", "用户")

    assert budget.calls == 2
    assert budget.input_tokens == 24
    assert budget.output_tokens == 6


def test_call_claude_http_error_uses_model_wording(monkeypatch, caplog):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret-value")
    monkeypatch.setattr(
        agent_service.requests,
        "post",
        lambda *args, **kwargs: FakeResponse(status_code=500, text="boom"),
    )
    caplog.set_level(logging.INFO, logger="src.agent.agent_service")

    with pytest.raises(RuntimeError, match="模型 API 调用失败") as excinfo:
        agent_service.call_claude("系统", "用户")

    assert "boom" not in str(excinfo.value)
    joined = "\n".join(record.getMessage() for record in caplog.records)
    assert "sk-secret-value" not in joined


def test_call_claude_disables_thinking_by_default(monkeypatch):
    captured = _capture_calls(monkeypatch)
    monkeypatch.delenv("MODEL_THINKING", raising=False)

    agent_service.call_claude("系统", "用户")

    assert captured["json"]["thinking"] == {"type": "disabled"}


def test_call_claude_can_leave_thinking_to_provider(monkeypatch):
    captured = _capture_calls(monkeypatch)
    monkeypatch.setenv("MODEL_THINKING", "default")

    agent_service.call_claude("系统", "用户")

    assert "thinking" not in captured["json"]


def test_max_model_calls_environment_fallbacks(monkeypatch):
    monkeypatch.setenv("MAX_MODEL_CALLS", "3")
    assert agent_service.max_model_calls() == 3

    for invalid in ("", "abc", "0", "-2"):
        monkeypatch.setenv("MAX_MODEL_CALLS", invalid)
        assert agent_service.max_model_calls() == agent_service.DEFAULT_MAX_MODEL_CALLS


def test_review_timeout_environment_fallbacks(monkeypatch):
    monkeypatch.setenv("REVIEW_TIMEOUT", "120")
    assert agent_service.review_timeout() == 120

    for invalid in ("", "abc", "0", "-1"):
        monkeypatch.setenv("REVIEW_TIMEOUT", invalid)
        assert agent_service.review_timeout() == agent_service.DEFAULT_REVIEW_TIMEOUT


def test_call_budget_enforces_total_review_timeout(monkeypatch, caplog):
    _capture_calls(monkeypatch)
    caplog.set_level(logging.WARNING, logger="agent.agent_service")

    with agent_service.call_budget(limit=10, timeout=0.01):
        time.sleep(0.02)
        with pytest.raises(agent_service.ReviewTimeout, match="总时长上限"):
            agent_service.call_claude("系统", "用户")

    assert "review_timeout" in caplog.text


def test_call_budget_passes_remaining_time_to_request(monkeypatch):
    captured = _capture_calls(monkeypatch)

    with agent_service.call_budget(limit=1, timeout=30):
        agent_service.call_claude("系统", "用户")

    assert 0 < captured["timeout"] <= 30


def test_report_retry_limit_is_one():
    assert agent_service.REPORT_RETRY_LIMIT == 1
