from datetime import date, datetime, timezone

import pytest

from common.schemas import Cart, Offer
from orchestrator.approval import approve, check_approval, describe_changes, recheck_cart


def make_offer(**changes):
    data = dict(store="a", product_id="A-101", name="Wireless Mouse M185",
                attributes={"color": "white"}, unit_price="13.50", quantity=2,
                shipping="5.50", tax="0", delivery_date=date(2026, 12, 22), in_stock=True)
    data.update(changes)
    return Offer(**data)


def test_approve_records_this_cart_as_it_is_now():
    cart = Cart(offers=[make_offer()])
    before = datetime.now(timezone.utc)

    approval = approve(cart)

    assert approval.cart_id == cart.cart_id
    assert approval.content_hash == cart.content_hash
    assert before <= approval.approved_at <= datetime.now(timezone.utc)


def test_unchanged_cart_passes():
    cart = Cart(offers=[make_offer()])
    approval = approve(cart)

    assert check_approval(approval, cart) == []


def test_no_approval_blocks():
    cart = Cart(offers=[make_offer()])

    assert check_approval(None, cart) == ["This cart has not been approved."]


def test_approval_for_another_cart_blocks():
    approval = approve(Cart(offers=[make_offer()]))
    other_cart = Cart(offers=[make_offer()])          # same content, new cart_id

    assert check_approval(approval, other_cart) == ["The approval is for a different cart."]


def test_price_change_after_approval_blocks():
    cart = Cart(offers=[make_offer()])
    approval = approve(cart)
    changed = Cart(cart_id=cart.cart_id, offers=[make_offer(unit_price="13.99")])

    assert check_approval(approval, changed) == ["The cart has changed since you approved it."]


def test_describe_changes_nothing_changed():
    assert describe_changes(make_offer(), make_offer()) == []


def test_describe_changes_price():
    changed = make_offer(unit_price="13.99")

    assert describe_changes(make_offer(), changed) == [
        "Wireless Mouse M185 [store A]: price 13.50 → 13.99"]


def test_describe_changes_out_of_stock():
    changed = make_offer(in_stock=False)

    assert describe_changes(make_offer(), changed) == [
        "Wireless Mouse M185 [store A]: now out of stock"]


class FakeAgent:
    """Stands in for a MerchantAgent: requote returns a fixed fresh offer per product (None = store failed)."""

    def __init__(self, store, fresh_by_product):
        self.store = store
        self.fresh_by_product = fresh_by_product

    async def requote(self, offer):
        return self.fresh_by_product.get(offer.product_id)


@pytest.mark.anyio
async def test_recheck_unchanged_cart_is_ok():
    cart = Cart(offers=[make_offer()])
    agents = [FakeAgent("a", {"A-101": make_offer()})]

    assert await recheck_cart(cart, approve(cart), agents) == []


@pytest.mark.anyio
async def test_recheck_price_change_blocks_with_reason():
    cart = Cart(offers=[make_offer()])
    agents = [FakeAgent("a", {"A-101": make_offer(unit_price="13.99")})]

    assert await recheck_cart(cart, approve(cart), agents) == [
        "Wireless Mouse M185 [store A]: price 13.50 → 13.99"]


@pytest.mark.anyio
async def test_recheck_store_failure_blocks():
    cart = Cart(offers=[make_offer()])
    agents = [FakeAgent("a", {})]                     # requote gives None

    assert await recheck_cart(cart, approve(cart), agents) == [
        "Store A could not confirm Wireless Mouse M185."]


@pytest.mark.anyio
async def test_recheck_without_approval_blocks():
    cart = Cart(offers=[make_offer()])
    agents = [FakeAgent("a", {"A-101": make_offer()})]

    assert await recheck_cart(cart, None, agents) == ["This cart has not been approved."]


@pytest.mark.anyio
async def test_recheck_unwatched_change_is_caught_by_hash():
    cart = Cart(offers=[make_offer()])
    agents = [FakeAgent("a", {"A-101": make_offer(attributes={"color": "black"})})]

    assert await recheck_cart(cart, approve(cart), agents) == [
        "The cart has changed since you approved it."]
