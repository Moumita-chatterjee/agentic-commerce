from datetime import date, datetime, timezone

from common.schemas import Cart, Offer
from orchestrator.approval import approve, check_approval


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
