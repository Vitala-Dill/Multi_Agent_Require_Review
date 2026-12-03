"""可编程的模型调用替身。

按“阶段 + 角色”排队响应，支持字符串、异常实例与无参可调用对象；
内部使用锁保护队列，可在多线程测试中安全复用。
"""

import threading


class FakeAgent:
    """与 call_agent(agent_key, stage, user_prompt) 签名一致的替身。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._queues: dict[tuple[str, str], list] = {}
        self._defaults: dict[str, object] = {}
        self.calls: list[tuple[str, str, str]] = []

    def queue(self, stage: str, agent_key: str, *responses) -> None:
        with self._lock:
            self._queues.setdefault((stage, agent_key), []).extend(responses)

    def set_default(self, stage: str, response) -> None:
        with self._lock:
            self._defaults[stage] = response

    def reset(self) -> None:
        with self._lock:
            self._queues.clear()
            self._defaults.clear()
            self.calls.clear()

    def __call__(self, agent_key: str, stage: str, user_prompt: str) -> str:
        with self._lock:
            self.calls.append((agent_key, stage, user_prompt))
            queue = self._queues.get((stage, agent_key))
            if queue:
                response = queue.pop(0)
            elif stage in self._defaults:
                response = self._defaults[stage]
            else:
                raise AssertionError(
                    f"FakeAgent 未配置响应：阶段={stage}，角色={agent_key}"
                )

        if isinstance(response, Exception):
            raise response
        if callable(response):
            return response()
        return response
