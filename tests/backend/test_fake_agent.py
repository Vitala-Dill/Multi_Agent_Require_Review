"""测试基座：可编程模型替身的行为与线程安全。"""

import threading

import pytest

from tests.fakes import FakeAgent


def test_queue_returns_responses_in_order():
    fake = FakeAgent()
    fake.queue("report", "product", "第一份", "第二份")

    assert fake("product", "report", "提示 1") == "第一份"
    assert fake("product", "report", "提示 2") == "第二份"


def test_default_response_is_used():
    fake = FakeAgent()
    fake.set_default("report", "阶段默认响应")

    assert fake("product", "report", "提示") == "阶段默认响应"
    assert fake("tester", "report", "提示") == "阶段默认响应"


def test_missing_response_raises_with_context():
    fake = FakeAgent()

    with pytest.raises(AssertionError) as excinfo:
        fake("ux", "report", "提示")

    message = str(excinfo.value)
    assert "report" in message
    assert "ux" in message


def test_exception_response_is_raised():
    fake = FakeAgent()
    fake.queue("report", "tester", RuntimeError("模型调用失败"))

    with pytest.raises(RuntimeError, match="模型调用失败"):
        fake("tester", "report", "提示")


def test_callable_response_is_invoked():
    fake = FakeAgent()
    invocations = []

    def responder():
        invocations.append("called")
        return "动态响应"

    fake.queue("report", "architect", responder)

    assert fake("architect", "report", "提示") == "动态响应"
    assert invocations == ["called"]


def test_calls_are_recorded():
    fake = FakeAgent()
    fake.set_default("report", "默认")
    fake.set_default("round1", "默认")

    fake("product", "report", "提示 1")
    fake("tester", "round1", "提示 2")

    assert fake.calls == [
        ("product", "report", "提示 1"),
        ("tester", "round1", "提示 2"),
    ]


def test_thread_safety():
    fake = FakeAgent()
    responses = [f"响应-{index}" for index in range(8)]
    fake.queue("report", "tester", *responses)

    results = []
    results_lock = threading.Lock()

    def worker():
        value = fake("tester", "report", "并发提示")
        with results_lock:
            results.append(value)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == sorted(responses)
    assert len(fake.calls) == 8


def test_fixture_patches_service(fake_agent):
    from src.agent import agent_service

    assert agent_service.call_agent is fake_agent
