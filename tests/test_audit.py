"""Audit log (M6): every request can be traced afterwards, including what the guardrails blocked."""

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace

import pytest

from agents.merchant_agent import MerchantAgent
from common.schemas import Cart, Item, Offer
from orchestrator import intent_parser
from orchestrator.approval import approve
from orchestrator.audit import audit, new_request, redact, use_request
from orchestrator.intent_parser import parse_intent
from orchestrator.payment import authorize_all


def events(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def make_offer(store, product_id, unit_price, quantity=1):
    return Offer(store=store, product_id=product_id, name=product_id, unit_price=unit_price, quantity=quantity,
                 shipping="0", tax="0", delivery_date=date(2026, 12, 22), in_stock=True)


def test_each_event_is_one_json_line_with_time_request_and_event(audit_log):
    request_id = new_request()
    audit("request", channel="cli", text="a mouse")
    audit("decision", kind="approval", total="25.90")

    lines = events(audit_log)
    assert [line["event"] for line in lines] == ["request", "decision"]
    assert all(line["request_id"] == request_id and line["ts"].endswith("+00:00") for line in lines)


def test_parallel_tasks_of_one_request_share_its_id(audit_log):
    async def store_call(store):
        audit("tool_call", store=store)

    async def request():
        new_request()
        await asyncio.gather(*(store_call(store) for store in "abc"))

    asyncio.run(request())
    assert len({line["request_id"] for line in events(audit_log)}) == 1


def test_web_ui_can_continue_a_request_later(audit_log):
    request_id = new_request()
    use_request(None)                      # a new rerun starts without one ...
    use_request(request_id)                # ... and picks the stored id up again
    audit("decision", kind="approval")
    assert events(audit_log)[0]["request_id"] == request_id


def test_approval_tokens_are_not_logged_in_full():
    safe = redact({"cart_id": "c1", "approval_token": "v1." + "a" * 100})
    assert safe["cart_id"] == "c1" and len(safe["approval_token"]) < 20


def test_a_failed_write_never_breaks_shopping(monkeypatch, tmp_path):
    (tmp_path / "not-a-folder").write_text("")
    monkeypatch.setenv("AUDIT_LOG", str(tmp_path / "not-a-folder" / "audit.jsonl"))
    audit("request", text="a mouse")       # must not raise


@pytest.mark.anyio
async def test_spending_cap_block_and_payment_decision_are_logged(audit_log):
    new_request()
    cart = Cart(offers=[make_offer("b", "B-205", "249.00", quantity=5)])
    await authorize_all(cart, approve(cart), agents=[])

    kinds = [(line["event"], line.get("kind") or line.get("rule")) for line in events(audit_log)]
    assert kinds == [("decision", "approval"), ("guardrail", "spending_cap")]


def test_llm_call_and_intent_decision_are_logged(monkeypatch, audit_log):
    def create(**kwargs):
        call = SimpleNamespace(function=SimpleNamespace(name="record_intent", arguments='{"items": [{"query": "mouse"}]}'))
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[call]))])
    monkeypatch.setattr(intent_parser, "Groq",
                        lambda **kwargs: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    new_request()
    parse_intent("a mouse")

    llm, decision = events(audit_log)
    assert llm["event"] == "llm_call" and llm["component"] == "intent_parser" and llm["ok"] is True
    assert decision["kind"] == "intent" and decision["result"] == "understood"


@pytest.mark.anyio
async def test_tool_calls_and_tool_limit_are_logged(audit_log):
    class Session:
        async def call_tool(self, name, arguments):
            reply = {"search_products": [{"product_id": "A-1", "name": "Mouse", "attributes": {}, "price": "5.00"}],
                     "check_inventory": {"available": True},
                     "get_shipping_quote": {"shipping": "1.00", "delivery_date": "2026-12-22"}}[name]
            return SimpleNamespace(is_error=False, structured_content={"result": reply})

    agent = MerchantAgent("a", max_tool_calls=2)

    @asynccontextmanager
    async def session():
        yield Session()
    agent.open_session = session
    new_request()
    await agent.get_offers(Item(query="mouse"))

    lines = events(audit_log)
    assert [(line["event"], line.get("tool")) for line in lines] == [
        ("tool_call", "search_products"), ("tool_call", "check_inventory"), ("guardrail", "get_shipping_quote")]
    assert lines[-1]["rule"] == "tool_call_limit"


def test_cart_over_the_cap_is_logged_before_any_approval(audit_log):
    """The early refusal (no Approve button) leaves a guardrail event and a cart decision in the log."""
    from orchestrator.approval import approval_blockers
    new_request()
    cart = Cart(offers=[make_offer("b", "B-205", "249.00", quantity=5)])

    blockers = approval_blockers(cart, budget=None)

    assert len(blockers) == 1 and "spending cap" in blockers[0]
    guardrail, decision = events(audit_log)
    assert (guardrail["event"], guardrail["rule"], guardrail["stage"]) == ("guardrail", "spending_cap", "cart")
    assert (decision["kind"], decision["approvable"]) == ("cart", False)


def test_cart_within_budget_and_cap_is_approvable_and_logged(audit_log):
    from orchestrator.approval import approval_blockers
    cart = Cart(offers=[make_offer("b", "B-101", "18.00")])
    assert approval_blockers(cart, budget=None) == []
    assert events(audit_log)[0]["approvable"] is True
