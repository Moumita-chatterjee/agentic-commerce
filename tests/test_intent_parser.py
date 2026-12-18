from datetime import date

import pytest

from common.schemas import ShoppingIntent
from orchestrator import intent_parser
from orchestrator.intent_parser import (
    IntentParseError,
    IntentRejected,
    NeedsClarification,
    check_business_rules,
    parse_intent,
)


VALID = {"items": [{"query": "mouse", "quantity": 2, "attributes": {"color": "black"}}]}
INVALID = {"items": [{"name": "mouse"}]}           # 'name' instead of 'query'


def fake_llm(replies, seen):
    """A stand-in for call_llm: returns the given replies in order, records each conversation."""
    replies = iter(replies)
    def call(messages):
        seen.append(list(messages))
        return next(replies)
    return call


def test_valid_reply_needs_one_call(monkeypatch):
    seen = []
    monkeypatch.setattr(intent_parser, "call_llm", fake_llm([VALID], seen))
    intent = parse_intent("2 black mice", today=date(2026, 12, 13))
    assert isinstance(intent, ShoppingIntent)
    assert intent.items[0].query == "mouse"
    assert len(seen) == 1


def test_invalid_reply_is_retried_with_the_error(monkeypatch):
    seen = []
    monkeypatch.setattr(intent_parser, "call_llm", fake_llm([INVALID, VALID], seen))
    intent = parse_intent("2 black mice", today=date(2026, 12, 13))
    assert intent.items[0].query == "mouse"
    assert len(seen) == 2
    retry_message = seen[1][-1]["content"]          # last message of the second call
    assert "query" in retry_message                 # the model is told what was wrong


def test_two_invalid_replies_raise(monkeypatch):
    seen = []
    monkeypatch.setattr(intent_parser, "call_llm", fake_llm([INVALID, INVALID], seen))
    with pytest.raises(IntentParseError):
        parse_intent("2 black mice", today=date(2026, 12, 13))
    assert len(seen) == 2                           # exactly one retry, no more

TODAY = date(2026, 12, 13)

def test_past_deadline_is_a_problem():
    intent = ShoppingIntent(items=[{"query": "mouse"}], deadline="2026-12-01")   # arrange
    problems = check_business_rules(intent, TODAY)                                # act
    assert problems == ["The deadline 2026-12-01 is in the past."]                # assert


def test_deadline_today_is_allowed():
    intent = ShoppingIntent(items=[{"query": "mouse"}], deadline=TODAY)
    assert check_business_rules(intent, TODAY) == []


def test_budget_over_cap_is_a_problem():
    intent = ShoppingIntent(items=[{"query": "mouse"}], budget={"amount": "5000"})
    assert check_business_rules(intent, TODAY) == ["The budget 5000 EUR is above the limit of 1000 EUR."]


def test_budget_at_cap_is_allowed():
    intent = ShoppingIntent(items=[{"query": "mouse"}], budget={"amount": "1000"})
    assert check_business_rules(intent, TODAY) == []


def test_no_budget_is_allowed():
    intent = ShoppingIntent(items=[{"query": "mouse"}])
    assert check_business_rules(intent, TODAY) == []


def test_quantity_over_limit_is_a_problem():
    intent = ShoppingIntent(items=[{"query": "mouse", "quantity": 500}])
    assert check_business_rules(intent, TODAY) == ["You asked for 500 x mouse; the limit is 10 per item."]


def test_quantity_at_limit_is_allowed():
    intent = ShoppingIntent(items=[{"query": "mouse", "quantity": 10}])
    assert check_business_rules(intent, TODAY) == []


def test_each_item_over_limit_is_reported():
    intent = ShoppingIntent(items=[
        {"query": "mouse", "quantity": 500},
        {"query": "kettle", "quantity": 20},
    ])
    assert check_business_rules(intent, TODAY) == [
        "You asked for 500 x mouse; the limit is 10 per item.",
        "You asked for 20 x kettle; the limit is 10 per item.",
    ]


def test_rule_problem_raises_without_retry(monkeypatch):
    seen = []
    too_many = {"items": [{"query": "mouse", "quantity": 500}]}
    monkeypatch.setattr(intent_parser, "call_llm", fake_llm([too_many], seen))
    with pytest.raises(IntentRejected) as caught:
        parse_intent("500 mice", today=TODAY)
    assert caught.value.problems == ["You asked for 500 x mouse; the limit is 10 per item."]
    assert len(seen) == 1                           # no retry for rule problems


def test_missing_info_asks_the_user(monkeypatch):
    seen = []
    vague = {"items": [{"query": "kitchen item"}],
             "missing_info": ["What kind of kitchen item are you looking for?"]}
    monkeypatch.setattr(intent_parser, "call_llm", fake_llm([vague], seen))
    with pytest.raises(NeedsClarification) as caught:
        parse_intent("something for my kitchen", today=TODAY)
    assert caught.value.questions == ["What kind of kitchen item are you looking for?"]
    assert len(seen) == 1                           # no retry: only the user can answer


def test_rule_problem_comes_before_missing_info(monkeypatch):
    seen = []
    vague_and_too_many = {"items": [{"query": "kitchen item", "quantity": 500}],
                          "missing_info": ["What kind of kitchen item are you looking for?"]}
    monkeypatch.setattr(intent_parser, "call_llm", fake_llm([vague_and_too_many], seen))
    with pytest.raises(IntentRejected):
        parse_intent("500 things for my kitchen", today=TODAY)


def test_prompt_lists_every_store_feature():
    from datetime import date
    from common.attributes import ATTRIBUTES
    from orchestrator.intent_parser import build_system_prompt
    prompt = build_system_prompt(date(2026, 12, 14))
    assert all(f"- {key}:" in prompt for key in ATTRIBUTES)
