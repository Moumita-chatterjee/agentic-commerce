from decimal import Decimal
import pytest
from pydantic import ValidationError
from common.schemas import Cart, Offer

def make_offer(**changes):
    """Build a valid Offer; pass keyword args to override any field."""
    data = dict(
        store="store_a", product_id="A-101", name="Wireless Mouse",
        unit_price="14.99", quantity=2, shipping="4.50", tax="0",
        delivery_date="2026-12-08", in_stock=True,
    )
    data.update(changes)
    return Offer(**data)


def test_valid_offer_computes_landed_cost():
    offer = make_offer()
    assert offer.landed_cost == Decimal("34.48")

def test_negative_price_is_rejected():
    with pytest.raises(ValidationError):
        make_offer(unit_price="-5")

def test_cart_hash_changes_when_price_changes():
    cart1 = Cart(offers=[make_offer()])
    hash1 = cart1.content_hash


    cart2 = Cart(offers=[make_offer(unit_price="19.99")])
    hash2 = cart2.content_hash

    assert hash1 != hash2

def test_cart_hash_is_same_for_identical_carts():
    cart1 = Cart(offers=[make_offer()])
    hash1 = cart1.content_hash

    cart2 = Cart(offers=[make_offer(unit_price="14.99")])
    hash2 = cart2.content_hash
    assert hash1 == hash2