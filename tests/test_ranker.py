from common.schemas import Offer
from orchestrator.ranker import rank_offers

# Like the real mouse offers: A is cheap and slow, B is pricey and fast, C is in between.
A = Offer(store="a", product_id="A-101", name="Mouse", unit_price="18.00", quantity=1,
          shipping="0", tax="0", delivery_date="2026-12-20", in_stock=True)
B = Offer(store="b", product_id="B-101", name="Mouse", unit_price="25.90", quantity=1,
          shipping="0", tax="0", delivery_date="2026-12-15", in_stock=True)
C = Offer(store="c", product_id="C-101", name="Mouse", unit_price="21.65", quantity=1,
          shipping="0", tax="0", delivery_date="2026-12-17", in_stock=True)


def ids(offers):
    return [o.product_id for o in offers]


def test_cheapest_sorts_by_landed_cost():
    assert ids(rank_offers([B, C, A], "cheapest")) == ["A-101", "C-101", "B-101"]


def test_fastest_sorts_by_delivery_date():
    assert ids(rank_offers([A, C, B], "fastest")) == ["B-101", "C-101", "A-101"]


def test_balanced_prefers_the_middle_option():
    # A: cost 0.00 + speed 1.00 = 1.00 / B: 1.00 + 0.00 = 1.00 / C: 0.46 + 0.40 = 0.86
    assert ids(rank_offers([A, B, C], "balanced"))[0] == "C-101"


def test_cheapest_breaks_ties_by_earlier_delivery():
    same_price_faster = C.model_copy(update={"product_id": "C-999", "unit_price": A.unit_price})
    assert ids(rank_offers([A, same_price_faster], "cheapest")) == ["C-999", "A-101"]


def test_empty_list_stays_empty():
    assert rank_offers([], "balanced") == []
