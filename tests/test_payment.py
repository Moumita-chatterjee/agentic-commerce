from datetime import date

import pytest

from common.schemas import Cart, Offer
from orchestrator.approval import approve
from orchestrator.payment import authorize_all


def make_offer(store, product_id, unit_price="10.00"):
    return Offer(store=store, product_id=product_id, name=product_id, unit_price=unit_price,
                 quantity=1, shipping="0", tax="0", delivery_date=date(2026, 12, 22), in_stock=True)


class FakeAgent:
    """Stands in for a MerchantAgent: authorize returns a fixed reply per product and records the token."""

    def __init__(self, store, replies):
        self.store = store
        self.replies = replies
        self.tokens = []

    async def authorize(self, offer, approval_token):
        self.tokens.append(approval_token)
        return self.replies[offer.product_id]


MOUSE = make_offer("a", "A-101")
KEYBOARD = make_offer("c", "C-201", "72.45")
CART = Cart(offers=[MOUSE, KEYBOARD])


@pytest.mark.anyio
async def test_all_reserved():
    agents = [FakeAgent("a", {"A-101": {"order_id": "o-1", "status": "authorized"}}),
              FakeAgent("c", {"C-201": {"order_id": "o-2", "status": "authorized"}})]

    reserved, failed = await authorize_all(CART, approve(CART), agents)

    assert reserved == [(MOUSE, "o-1"), (KEYBOARD, "o-2")]
    assert failed == []
    assert agents[0].tokens == [CART.content_hash]          # the approved fingerprint is the token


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
