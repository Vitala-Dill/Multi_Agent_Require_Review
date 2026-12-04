"""投票校验与结论计算的纯函数测试。"""

import copy

import pytest

from agent import agent_service

ROLE_ORDER = ["product", "architect", "tester", "ux"]
ROLE_NAMES = {
    "product": "产品经理",
    "architect": "系统架构师",
    "tester": "测试工程师",
    "ux": "用户体验设计师",
}


def _vote(agent: str, vote: str = "通过", reason: str = "理由充分") -> dict:
    return {"agent": agent, "vote": vote, "reason": reason}


def _payload(votes: list[dict] | None = None) -> dict:
    if votes is None:
        votes = [
            _vote("product", "通过", "需求完整"),
            _vote("architect", "有条件通过", "需补充容量方案"),
            _vote("tester", "不通过", "缺少验收标准"),
            _vote("ux", "通过", "路径清晰"),
        ]
    return {"votes": copy.deepcopy(votes)}


def test_constants_match_contract():
    assert agent_service.VOTE_OPTIONS == ("通过", "有条件通过", "不通过")
    assert agent_service.REVIEWER_KEYS == ROLE_ORDER
    assert agent_service.REASON_LABELS == frozenset(agent_service.VOTE_OPTIONS)


def test_validate_accepts_four_in_order():
    votes = agent_service.validate_votes(_payload())

    assert [item["agent"] for item in votes] == ROLE_ORDER
    assert [item["agent_name"] for item in votes] == [
        ROLE_NAMES[key] for key in ROLE_ORDER
    ]
    assert [item["vote"] for item in votes] == ["通过", "有条件通过", "不通过", "通过"]
    assert all(item["reason"] for item in votes)


def test_validate_rejects_missing_votes_key():
    with pytest.raises(RuntimeError):
        agent_service.validate_votes({})


def test_validate_rejects_non_dict_payload():
    with pytest.raises(RuntimeError):
        agent_service.validate_votes([_vote("product")])


def test_validate_rejects_non_list():
    with pytest.raises(RuntimeError):
        agent_service.validate_votes({"votes": {"product": "通过"}})


@pytest.mark.parametrize("count", [3, 5])
def test_validate_rejects_wrong_count(count):
    votes = [_vote(ROLE_ORDER[index % len(ROLE_ORDER)]) for index in range(count)]

    with pytest.raises(RuntimeError, match="4"):
        agent_service.validate_votes(_payload(votes))


def test_validate_rejects_duplicate_agent():
    votes = [
        _vote("product"),
        _vote("product"),
        _vote("tester"),
        _vote("ux"),
    ]

    with pytest.raises(RuntimeError, match="重复"):
        agent_service.validate_votes(_payload(votes))


def test_validate_sorts_to_fixed_order():
    votes = list(reversed(_payload()["votes"]))

    result = agent_service.validate_votes({"votes": votes})

    assert [item["agent"] for item in result] == ROLE_ORDER


def test_validate_rejects_unknown_agent():
    votes = [_vote("ceo"), _vote("architect"), _vote("tester"), _vote("ux")]

    with pytest.raises(RuntimeError, match="未知角色"):
        agent_service.validate_votes(_payload(votes))


@pytest.mark.parametrize("bad_vote", ["弃权", "agreed", ""])
def test_validate_rejects_invalid_vote(bad_vote):
    votes = _payload()["votes"]
    votes[0]["vote"] = bad_vote

    with pytest.raises(RuntimeError, match="投票值不合法"):
        agent_service.validate_votes({"votes": votes})


def test_validate_strips_vote_whitespace():
    votes = _payload()["votes"]
    votes[0]["vote"] = " 通过 "

    result = agent_service.validate_votes({"votes": votes})

    assert result[0]["vote"] == "通过"


@pytest.mark.parametrize("reason", ["", "   "])
def test_validate_rejects_empty_reason(reason):
    votes = _payload()["votes"]
    votes[0]["reason"] = reason

    with pytest.raises(RuntimeError, match="理由为空"):
        agent_service.validate_votes({"votes": votes})


@pytest.mark.parametrize("label", ["通过", "有条件通过", "不通过"])
def test_validate_rejects_label_only_reason(label):
    votes = _payload()["votes"]
    votes[0]["reason"] = label

    with pytest.raises(RuntimeError, match="过于简略"):
        agent_service.validate_votes({"votes": votes})


def test_validate_rejects_non_dict_vote_item():
    with pytest.raises(RuntimeError, match="格式不合法"):
        agent_service.validate_votes({"votes": ["通过", "有条件通过", "不通过", "通过"]})


def test_validate_does_not_mutate_input():
    payload = _payload()
    payload["votes"][0]["vote"] = " 通过 "
    original = copy.deepcopy(payload)

    agent_service.validate_votes(payload)

    assert payload == original
