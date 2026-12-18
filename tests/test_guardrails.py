"""Guardrails (M6): each test shows a guardrail blocking an unsafe action."""

from datetime import date
from decimal import Decimal

import pytest

from common.schemas import Cart, Offer
from orchestrator.approval import approve
from orchestrator.guardrails import SPENDING_CAP, spending_cap_problem
from orchestrator.payment import authorize_all


def make_offer(store, product_id, unit_price, quantity=1, shipping="0"):
    return Offer(store=store, product_id=product_id, name=product_id, unit_price=unit_price,
                 quantity=quantity, shipping=shipping, tax="0", delivery_date=date(2026, 12, 22), in_stock=True)


class RecordingAgent:
    """A fake store agent that records every call, to prove whether a store was contacted at all."""

    def __init__(self, store):
        self.store = store
        self.calls = []

    async def authorize(self, offer, approval_token, payment_method):
        self.calls.append(("authorize", offer.product_id))
        return {"order_id": f"o-{offer.product_id}", "status": "authorized"}


# --- 1. Hard spending cap -------------------------------------------------------------------

def test_spending_cap_allows_up_to_the_cap():
    assert spending_cap_problem(Decimal("999.99")) is None
    assert spending_cap_problem(SPENDING_CAP) is None                 # exactly at the cap is allowed


def test_spending_cap_refuses_above_the_cap():
    problem = spending_cap_problem(SPENDING_CAP + Decimal("0.01"))
    assert "spending cap" in problem


@pytest.mark.anyio
async def test_cart_over_the_cap_contacts_no_store():
    """5 espresso machines at 249 EUR = 1245 EUR: refused before any store is asked to reserve money."""
    cart = Cart(offers=[make_offer("b", "B-205", "249.00", quantity=5)])
    agent = RecordingAgent("b")

    reserved, failed = await authorize_all(cart, approve(cart), [agent])

    assert reserved == []
    assert "spending cap" in failed[0][1]
    assert agent.calls == []                                            # the store was never contacted


@pytest.mark.anyio
async def test_cart_split_across_stores_counts_the_whole_purchase():
    """Two stores, each under the cap, but together over it: still refused (the cap is per purchase)."""
    cart = Cart(offers=[make_offer("b", "B-205", "249.00", quantity=3),    # 747.00
                        make_offer("c", "C-111", "93.45", quantity=3)])    # 280.35 -> 1027.35 in total
    agents = [RecordingAgent("b"), RecordingAgent("c")]

    reserved, failed = await authorize_all(cart, approve(cart), agents)

    assert reserved == [] and len(failed) == 2
    assert agents[0].calls == [] and agents[1].calls == []


@pytest.mark.anyio
async def test_cart_under_the_cap_is_reserved():
    cart = Cart(offers=[make_offer("b", "B-205", "249.00", quantity=2)])    # 498.00
    agent = RecordingAgent("b")

    reserved, failed = await authorize_all(cart, approve(cart), [agent])

    assert failed == [] and len(reserved) == 1
    assert agent.calls == [("authorize", "B-205")]
