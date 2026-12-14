from datetime import date

from common.schemas import Budget, Offer, ShoppingIntent
from orchestrator.constraints import (
    cart_within_budget,
    check_offer,
    meets_deadline,
    split_offers,
    within_budget,
)


def make_offer(**changes):
    """Store B's black mouse, 2 units: 2 x 18.00 + 9.40 shipping = 45.40 landed cost."""
    data = dict(
        store="b", product_id="B-101", name="Wireless Mouse M185",
        unit_price="18.00", quantity=2, shipping="9.40", tax="0",
        delivery_date="2026-12-15", in_stock=True,
    )
    data.update(changes)
    return Offer(**data)


def test_offer_under_total_budget_fits():
    assert within_budget(make_offer(), Budget(amount="50"))


def test_offer_exactly_at_budget_fits():
    assert within_budget(make_offer(), Budget(amount="45.40"))


def test_offer_over_total_budget_does_not_fit():
    assert not within_budget(make_offer(), Budget(amount="45.39"))


def test_per_item_budget_includes_shipping():
    # 18.00 per mouse looks fine, but with shipping it is 22.70 each (option A)
    assert not within_budget(make_offer(), Budget(amount="20", scope="per_item"))


def test_no_budget_always_fits():
    assert within_budget(make_offer(), None)


def test_offer_before_deadline_fits():
    assert meets_deadline(make_offer(), date(2026, 12, 18))


def test_offer_on_deadline_day_fits():
    assert meets_deadline(make_offer(), date(2026, 12, 15))


def test_offer_after_deadline_does_not_fit():
    assert not meets_deadline(make_offer(), date(2026, 12, 14))


def test_no_deadline_always_fits():
    assert meets_deadline(make_offer(), None)


def make_intent(**changes):
    """2 mice with no budget and no deadline; pass keyword args to add constraints."""
    return ShoppingIntent(items=[{"query": "mouse", "quantity": 2}], **changes)


def test_offer_meeting_all_constraints_has_no_reasons():
    intent = make_intent(budget={"amount": "50"}, deadline="2026-12-18")
    assert check_offer(make_offer(), intent) == []


def test_out_of_stock_offer_is_reported():
    assert check_offer(make_offer(in_stock=False), make_intent()) == ["out of stock"]


def test_every_failed_constraint_is_reported():
    intent = make_intent(budget={"amount": "30"}, deadline="2026-12-14")
    offer = make_offer(in_stock=False)
    assert check_offer(offer, intent) == ["out of stock", "over budget", "arrives too late"]


def test_split_keeps_valid_and_rejected_apart():
    cheap = make_offer(product_id="A-101", shipping="0")              # 36.00
    pricey = make_offer(product_id="B-101")                          # 45.40
    valid, rejected = split_offers([cheap, pricey], make_intent(budget={"amount": "40"}))
    assert valid == [cheap]
    assert rejected == [(pricey, ["over budget"])]


def test_split_all_offers_rejected():
    offers = [make_offer(in_stock=False), make_offer(delivery_date="2026-12-30")]
    valid, rejected = split_offers(offers, make_intent(deadline="2026-12-20"))
    assert valid == []
    assert [reasons for _, reasons in rejected] == [["out of stock"], ["arrives too late"]]


def test_split_no_offers_at_all():
    assert split_offers([], make_intent()) == ([], [])


def test_cart_over_total_budget_together():
    # each offer fits 80 on its own, but together they cost 95
    keyboard = make_offer(product_id="A-1", unit_price="70", quantity=1, shipping="0")
    mouse = make_offer(product_id="A-2", unit_price="25", quantity=1, shipping="0")
    assert not cart_within_budget([keyboard, mouse], Budget(amount="80"))


def test_cart_exactly_at_total_budget_fits():
    keyboard = make_offer(product_id="A-1", unit_price="55", quantity=1, shipping="0")
    mouse = make_offer(product_id="A-2", unit_price="25", quantity=1, shipping="0")
    assert cart_within_budget([keyboard, mouse], Budget(amount="80"))


def test_cart_with_per_item_budget_or_no_budget_fits():
    offers = [make_offer(), make_offer()]
    assert cart_within_budget(offers, Budget(amount="1", scope="per_item"))
    assert cart_within_budget(offers, None)
