from datetime import date

import pytest

from common.schemas import ShoppingIntent
from orchestrator import intent_parser
from orchestrator.intent_parser import IntentParseError, parse_intent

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
