import pytest

from common.schemas import Item, Offer, ShoppingIntent
from orchestrator.orchestrator import ItemResult, build_cart, explain_no_offers, find_offers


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
    assert [o.product_id for o in results[1].valid] == ["B-2", "A-2"]      # ranked: cheapest first


@pytest.mark.anyio
async def test_find_offers_splits_valid_and_rejected():
    store = FakeAgent({"mouse": [make_offer("A-2", "25"), make_offer("A-3", "15", in_stock=False)]})
    intent = ShoppingIntent(items=[{"query": "mouse"}])
    [result] = await find_offers(intent, [store])
    assert [o.product_id for o in result.valid] == ["A-2"]
    assert [(o.product_id, reasons) for o, reasons in result.rejected] == [("A-3", ["out of stock"])]


def test_explain_when_nothing_was_found():
    result = ItemResult(item=Item(query="keyboard"), valid=[], rejected=[])
    assert explain_no_offers(result) == 'No store has "keyboard" matching your request.'


def test_explain_counts_each_reason():
    rejected = [
        (make_offer("A-1", "90"), ["over budget"]),
        (make_offer("B-1", "95"), ["over budget"]),
        (make_offer("C-1", "70"), ["arrives too late"]),
    ]
    result = ItemResult(item=Item(query="keyboard"), valid=[], rejected=rejected)
    assert explain_no_offers(result) == (
        'No offer for "keyboard" meets your constraints (3 checked): '
        "over budget (2), arrives too late (1)."
    )


def test_explain_offer_failing_two_constraints():
    rejected = [(make_offer("A-1", "90"), ["over budget", "arrives too late"])]
    result = ItemResult(item=Item(query="keyboard"), valid=[], rejected=rejected)
    assert explain_no_offers(result) == (
        'No offer for "keyboard" meets your constraints (1 checked): '
        "over budget (1), arrives too late (1)."
    )


def test_build_cart_takes_top_pick_of_each_item():
    results = [
        ItemResult(item=Item(query="keyboard"), valid=[make_offer("A-1", "70"), make_offer("C-1", "72")], rejected=[]),
        ItemResult(item=Item(query="mouse"), valid=[make_offer("B-2", "20")], rejected=[]),
    ]
    cart = build_cart(results)
    assert [o.product_id for o in cart.offers] == ["A-1", "B-2"]
    assert cart.total == 90
    assert cart.status == "pending_approval"


def test_build_cart_none_when_an_item_has_no_offer():
    results = [
        ItemResult(item=Item(query="keyboard"), valid=[make_offer("A-1", "70")], rejected=[]),
        ItemResult(item=Item(query="mouse"), valid=[], rejected=[]),
    ]
    assert build_cart(results) is None
