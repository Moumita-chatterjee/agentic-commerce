import pytest

from common.schemas import Offer, ShoppingIntent
from orchestrator.orchestrator import find_offers


def make_offer(product_id, landed, in_stock=True):
    """A one-unit offer whose landed cost is all unit price (no shipping)."""
    return Offer(store=product_id[0].lower(), product_id=product_id, name=product_id,
                 unit_price=landed, quantity=1, shipping="0", tax="0",
                 delivery_date="2026-12-16", in_stock=in_stock)


class FakeAgent:
    """Stands in for a MerchantAgent: returns fixed offers per query, no store server needed."""

    def __init__(self, offers_by_query):
        self.offers_by_query = offers_by_query

    async def get_offers(self, item):
        return self.offers_by_query.get(item.query, [])


@pytest.mark.anyio
async def test_find_offers_keeps_items_apart():
    store_a = FakeAgent({"keyboard": [make_offer("A-1", "70")], "mouse": [make_offer("A-2", "25")]})
    store_b = FakeAgent({"mouse": [make_offer("B-2", "20")]})
    intent = ShoppingIntent(items=[{"query": "keyboard"}, {"query": "mouse"}])
    results = await find_offers(intent, [store_a, store_b])
    assert [r.item.query for r in results] == ["keyboard", "mouse"]
    assert [o.product_id for o in results[0].valid] == ["A-1"]
    assert [o.product_id for o in results[1].valid] == ["A-2", "B-2"]


@pytest.mark.anyio
async def test_find_offers_splits_valid_and_rejected():
    store = FakeAgent({"mouse": [make_offer("A-2", "25"), make_offer("A-3", "15", in_stock=False)]})
    intent = ShoppingIntent(items=[{"query": "mouse"}])
    [result] = await find_offers(intent, [store])
    assert [o.product_id for o in result.valid] == ["A-2"]
    assert [(o.product_id, reasons) for o, reasons in result.rejected] == [("A-3", ["out of stock"])]
