"""投票校验与结论计算的纯函数测试。"""

import copy
import itertools
import json
import os

import pytest
import requests

import database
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


def _votes_from_values(values: tuple[str, ...] | list[str]) -> list[dict]:
    return [
        _vote(agent, value, f"{ROLE_NAMES[agent]}的具体理由")
        for agent, value in zip(ROLE_ORDER, values)
    ]


def test_four_pass_is_pass():
    assert agent_service.compute_verdict(_votes_from_values(["通过"] * 4)) == "通过"


def test_one_conditional_is_conditional():
    values = ["有条件通过", "通过", "通过", "通过"]

    assert agent_service.compute_verdict(_votes_from_values(values)) == "有条件通过"


def test_four_conditional_is_conditional():
    values = ["有条件通过"] * 4

    assert agent_service.compute_verdict(_votes_from_values(values)) == "有条件通过"


def test_two_oppose_is_reject():
    values = ["不通过", "不通过", "通过", "通过"]

    assert agent_service.compute_verdict(_votes_from_values(values)) == "不通过"


def test_three_oppose_is_reject():
    values = ["不通过", "不通过", "不通过", "通过"]

    assert agent_service.compute_verdict(_votes_from_values(values)) == "不通过"


def test_two_oppose_dominates_conditional():
    values = ["不通过", "不通过", "有条件通过", "有条件通过"]

    assert agent_service.compute_verdict(_votes_from_values(values)) == "不通过"


def test_one_oppose_with_conditional():
    values = ["不通过", "有条件通过", "通过", "通过"]

    assert agent_service.compute_verdict(_votes_from_values(values)) == "有条件通过"


def test_four_oppose_is_reject():
    values = ["不通过"] * 4

    assert agent_service.compute_verdict(_votes_from_values(values)) == "不通过"


@pytest.mark.parametrize("count", [3, 5])
def test_compute_rejects_wrong_count(count):
    votes = [_vote(ROLE_ORDER[index % len(ROLE_ORDER)]) for index in range(count)]

    with pytest.raises(RuntimeError, match="4"):
        agent_service.compute_verdict(votes)


def test_compute_rejects_non_list():
    with pytest.raises(RuntimeError):
        agent_service.compute_verdict({"product": "通过"})


def test_compute_rejects_invalid_vote():
    votes = _votes_from_values(["通过"] * 4)
    votes[0]["vote"] = "弃权"

    with pytest.raises(RuntimeError, match="投票值不合法"):
        agent_service.compute_verdict(votes)


def test_reason_does_not_affect_verdict():
    votes = _votes_from_values(["不通过", "通过", "通过", "通过"])
    changed = copy.deepcopy(votes)
    for item in changed:
        item["reason"] = "完全不同的理由文本"

    assert agent_service.compute_verdict(votes) == agent_service.compute_verdict(
        changed
    )


def test_compute_does_not_mutate_input():
    votes = _votes_from_values(["不通过", "有条件通过", "通过", "通过"])
    original = copy.deepcopy(votes)

    agent_service.compute_verdict(votes)

    assert votes == original


COMBINATIONS = list(itertools.product(agent_service.VOTE_OPTIONS, repeat=4))


def _expected_verdict(values: tuple[str, ...]) -> str:
    if values.count("不通过") >= 2:
        return "不通过"
    if "有条件通过" in values:
        return "有条件通过"
    return "通过"


@pytest.mark.parametrize("values", COMBINATIONS)
def test_all_key_vote_combinations(values):
    votes = _votes_from_values(list(values))

    assert agent_service.compute_verdict(votes) == _expected_verdict(values)


def test_verdict_distribution():
    counts = {option: 0 for option in agent_service.VOTE_OPTIONS}
    for values in COMBINATIONS:
        counts[agent_service.compute_verdict(_votes_from_values(list(values)))] += 1

    expected_reject = sum(
        1 for values in COMBINATIONS if values.count("不通过") >= 2
    )
    expected_conditional = sum(
        1
        for values in COMBINATIONS
        if values.count("不通过") < 2 and "有条件通过" in values
    )
    expected_pass = sum(
        1
        for values in COMBINATIONS
        if values.count("不通过") < 2 and "有条件通过" not in values
    )

    assert counts == {
        "通过": expected_pass,
        "有条件通过": expected_conditional,
        "不通过": expected_reject,
    }
    assert sum(counts.values()) == 81
    assert all(count > 0 for count in counts.values())


@pytest.mark.parametrize("values", COMBINATIONS)
def test_validate_then_compute_roundtrip(values):
    payload = {"votes": list(reversed(_votes_from_values(list(values))))}

    normalized = agent_service.validate_votes(payload)

    assert [item["agent"] for item in normalized] == ROLE_ORDER
    assert agent_service.compute_verdict(normalized) == _expected_verdict(values)


def test_voting_functions_are_io_free(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("纯函数不得访问数据库、模型或环境变量")

    monkeypatch.setattr(database, "get_conn", forbidden)
    monkeypatch.setattr(requests, "post", forbidden)
    monkeypatch.setattr(agent_service, "call_claude", forbidden, raising=False)
    monkeypatch.setattr(agent_service, "call_agent", forbidden, raising=False)
    monkeypatch.setattr(agent_service.os, "getenv", forbidden)

    votes = agent_service.validate_votes(_payload())
    verdict = agent_service.compute_verdict(votes)

    assert verdict == "有条件通过"
    assert not os.path.exists(os.environ["DB_PATH"])


def test_parse_moderator_output_delegates_to_validate_votes(monkeypatch):
    votes = _payload()["votes"]
    votes[0]["vote"] = " 通过 "
    votes.reverse()
    text = (
        "## 评审概述\n\n内容\n\n<!--VOTES_JSON-->\n"
        + json.dumps({"votes": votes}, ensure_ascii=False)
    )

    calls = []
    original = agent_service.validate_votes

    def spy(payload):
        calls.append(payload)
        return original(payload)

    monkeypatch.setattr(agent_service, "validate_votes", spy)

    report, normalized = agent_service.parse_moderator_output(text)

    assert len(calls) == 1
    assert "VOTES_JSON" not in report
    assert [item["agent"] for item in normalized] == ROLE_ORDER
    assert normalized[0]["vote"] == "通过"
