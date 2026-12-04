"""数据层：会话状态与并发抢占。"""

import threading

from src import database


def test_concurrent_claim_only_one_wins(db):
    """两个线程同时抢占同一 pending 会话，恰好一个成功。"""
    database.create_session("s-concurrent", "并发会话", "需求.md", "正文")

    barrier = threading.Barrier(2)
    results: list[bool] = []
    results_lock = threading.Lock()

    def worker():
        barrier.wait()
        claimed = database.claim_session("s-concurrent", 2)
        with results_lock:
            results.append(claimed)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == [False, True]
    session = database.get_session("s-concurrent")
    assert session is not None
    assert session["status"] == "running"
