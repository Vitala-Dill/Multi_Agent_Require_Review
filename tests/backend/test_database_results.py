"""数据层：评审结果事务化写入、查询与清理。"""

import pytest

from src import database

ROLE_ORDER = ("product", "architect", "tester", "ux")


def _votes(reverse: bool = False) -> list[dict]:
    votes = [
        {"agent": "product", "agent_name": "产品经理", "vote": "通过", "reason": "需求完整"},
        {
            "agent": "architect",
            "agent_name": "系统架构师",
            "vote": "有条件通过",
            "reason": "需补充容量方案",
        },
        {
            "agent": "tester",
            "agent_name": "测试工程师",
            "vote": "不通过",
            "reason": "缺少验收标准",
        },
        {
            "agent": "ux",
            "agent_name": "用户体验设计师",
            "vote": "有条件通过",
            "reason": "异常态未定义",
        },
    ]
    return list(reversed(votes)) if reverse else votes


def _messages() -> list[dict]:
    return [
        {
            "round": 1,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "第一轮发言",
        },
        {
            "round": 2,
            "agent": "product",
            "agent_name": "产品经理",
            "content": "第二轮发言",
        },
    ]


def _result(**overrides) -> dict:
    result = {
        "messages": _messages(),
        "votes": _votes(),
        "report": "# 评审报告\n\n四段内容",
        "verdict": "有条件通过",
    }
    result.update(overrides)
    return result


def _running_session(session_id: str = "s-result") -> None:
    database.create_session(session_id, "评审会话", "需求.md", "正文")
    assert database.claim_session(session_id, 2)


def test_save_review_result_roundtrip(db):
    _running_session()

    database.save_review_result("s-result", _result())

    messages = database.get_messages("s-result")
    assert [(item["round"], item["agent"], item["content"]) for item in messages] == [
        (1, "product", "第一轮发言"),
        (2, "product", "第二轮发言"),
    ]
    votes = database.get_votes("s-result")
    assert [item["agent"] for item in votes] == list(ROLE_ORDER)
    assert votes[0]["reason"] == "需求完整"

    session = database.get_session("s-result")
    assert session is not None
    assert session["status"] == "done"
    assert session["verdict"] == "有条件通过"
    assert session["final_report"] == "# 评审报告\n\n四段内容"


def test_save_review_result_replaces_old_results(db):
    _running_session()
    database.save_review_result("s-result", _result())

    database.save_review_result(
        "s-result",
        _result(
            messages=[
                {
                    "round": 1,
                    "agent": "product",
                    "agent_name": "产品经理",
                    "content": "覆盖后的发言",
                }
            ],
            votes=[{**item, "vote": "通过"} for item in _votes()],
            report="# 新报告",
            verdict="通过",
        ),
    )

    messages = database.get_messages("s-result")
    assert [item["content"] for item in messages] == ["覆盖后的发言"]
    votes = database.get_votes("s-result")
    assert [item["vote"] for item in votes] == ["通过"] * 4
    session = database.get_session("s-result")
    assert session is not None
    assert session["verdict"] == "通过"
    assert session["final_report"] == "# 新报告"


def test_save_review_result_rolls_back_on_wrong_vote_count(db):
    _running_session()

    with pytest.raises(ValueError):
        database.save_review_result("s-result", _result(votes=_votes()[:3]))

    assert database.get_messages("s-result") == []
    assert database.get_votes("s-result") == []
    session = database.get_session("s-result")
    assert session is not None
    assert session["status"] == "running"
    assert session["verdict"] is None
    assert session["final_report"] is None


def test_save_review_result_rolls_back_on_duplicate_agent(db):
    _running_session()
    duplicate_votes = _votes()
    duplicate_votes[1]["agent"] = "product"

    with pytest.raises(ValueError):
        database.save_review_result("s-result", _result(votes=duplicate_votes))

    assert database.get_messages("s-result") == []
    assert database.get_votes("s-result") == []
    session = database.get_session("s-result")
    assert session is not None
    assert session["status"] == "running"


def test_save_review_result_rolls_back_on_message_write_failure(db):
    _running_session()
    database.save_review_result("s-result", _result())

    bad_result = _result(
        messages=[{"round": 1, "agent": "product", "agent_name": "产品经理"}]
    )
    with pytest.raises(KeyError):
        database.save_review_result("s-result", bad_result)

    assert len(database.get_messages("s-result")) == 2
    assert len(database.get_votes("s-result")) == 4
    session = database.get_session("s-result")
    assert session is not None
    assert session["status"] == "done"
    assert session["verdict"] == "有条件通过"


def test_clear_session_results_keeps_session_and_document(db):
    _running_session()
    database.save_review_result("s-result", _result())

    database.clear_session_results("s-result")

    assert database.get_messages("s-result") == []
    assert database.get_votes("s-result") == []
    session = database.get_session("s-result")
    assert session is not None
    assert session["status"] == "done"
    document = database.get_document("s-result")
    assert document is not None
    assert document["content"] == "正文"


def test_get_votes_orders_by_fixed_role_order(db):
    _running_session()

    database.save_review_result("s-result", _result(votes=_votes(reverse=True)))

    assert [item["agent"] for item in database.get_votes("s-result")] == list(
        ROLE_ORDER
    )


def test_legacy_session_has_empty_results(db):
    database.create_session("s-legacy", "旧会话", "旧需求.md", "旧正文")

    assert database.get_messages("s-legacy") == []
    assert database.get_votes("s-legacy") == []
    session = database.get_session("s-legacy")
    assert session is not None
    assert session["verdict"] is None
