from datetime import date

import pytest

from common.schemas import Cart, Offer
from orchestrator.approval import approve, offer_token
from orchestrator.payment import authorize_all, cancel_all, capture_all


def make_offer(store, product_id, unit_price="10.00"):
    return Offer(store=store, product_id=product_id, name=product_id, unit_price=unit_price,
                 quantity=1, shipping="0", tax="0", delivery_date=date(2026, 12, 22), in_stock=True)


class FakeAgent:
    """Stands in for a MerchantAgent: authorize returns a fixed reply per product and records the token."""

    def __init__(self, store, replies=None):
        self.store = store
        self.replies = replies or {}
        self.tokens = []
        self.cards = []
        self.captured = []
        self.cancelled = []

    async def authorize(self, offer, approval_token, payment_method):
        self.tokens.append(approval_token)
        self.cards.append(payment_method)
        return self.replies[offer.product_id]

    async def capture(self, order_id):
        self.captured.append(order_id)
        return {"order_id": order_id, "status": "paid"}

    async def cancel(self, order_id):
        self.cancelled.append(order_id)
        return {"order_id": order_id, "status": "cancelled"}


MOUSE = make_offer("a", "A-101")
KEYBOARD = make_offer("c", "C-201", "72.45")
CART = Cart(offers=[MOUSE, KEYBOARD])


@pytest.mark.anyio
async def test_all_reserved():
    agents = [FakeAgent("a", {"A-101": {"order_id": "o-1", "status": "authorized"}}),
              FakeAgent("c", {"C-201": {"order_id": "o-2", "status": "authorized"}})]

    approval = approve(CART)
    reserved, failed = await authorize_all(CART, approval, agents)

    assert reserved == [(MOUSE, "o-1"), (KEYBOARD, "o-2")]
    assert failed == []
    assert agents[0].tokens == [offer_token(MOUSE, approval)]     # each store gets its own signed token


@pytest.mark.anyio
async def test_one_declined():
    agents = [FakeAgent("a", {"A-101": {"order_id": "o-1", "status": "authorized"}}),
              FakeAgent("c", {"C-201": {"error": "Payment declined: Your card was declined."}})]

    reserved, failed = await authorize_all(CART, approve(CART), agents)

    assert reserved == [(MOUSE, "o-1")]
    assert failed == [(KEYBOARD, "Payment declined: Your card was declined.")]


@pytest.mark.anyio
async def test_all_failed():
    agents = [FakeAgent("a", {"A-101": {"error": "Store A did not answer (TimeoutError)"}}),
              FakeAgent("c", {"C-201": {"error": "Payment declined: Your card was declined."}})]

    reserved, failed = await authorize_all(CART, approve(CART), agents)

    assert reserved == []
    assert [offer for offer, reason in failed] == [MOUSE, KEYBOARD]


@pytest.mark.anyio
async def test_capture_all_captures_each_order_at_its_store():
    agents = [FakeAgent("a"), FakeAgent("c")]

    results = await capture_all([(MOUSE, "o-1"), (KEYBOARD, "o-2")], agents)

    assert agents[0].captured == ["o-1"] and agents[1].captured == ["o-2"]
    assert [(offer, reply["status"]) for offer, reply in results] == [(MOUSE, "paid"), (KEYBOARD, "paid")]
    assert agents[0].cancelled == [] and agents[1].cancelled == []


@pytest.mark.anyio
async def test_cancel_all_releases_each_order():
    agents = [FakeAgent("a"), FakeAgent("c")]

    results = await cancel_all([(MOUSE, "o-1")], agents)

    assert agents[0].cancelled == ["o-1"]
    assert agents[1].cancelled == []                         # nothing reserved at store C
    assert [reply["status"] for _, reply in results] == ["cancelled"]


@pytest.mark.anyio
async def test_nothing_reserved_calls_no_store():
    agents = [FakeAgent("a"), FakeAgent("c")]

    assert await capture_all([], agents) == []
    assert agents[0].captured == [] and agents[1].captured == []


@pytest.mark.anyio
async def test_payment_methods_choose_the_card_per_store():
    agents = [FakeAgent("a", {"A-101": {"order_id": "o-1"}}),
              FakeAgent("c", {"C-201": {"order_id": "o-2"}})]

    await authorize_all(CART, approve(CART), agents, {"c": "pm_card_chargeDeclined"})

    assert agents[0].cards == ["pm_card_visa"]               # not listed: the default card
    assert agents[1].cards == ["pm_card_chargeDeclined"]
