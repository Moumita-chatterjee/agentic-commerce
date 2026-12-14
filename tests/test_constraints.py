from common.schemas import Budget, Offer
from orchestrator.constraints import within_budget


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
