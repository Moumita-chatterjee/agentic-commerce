import shutil
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest

from agents.merchant_agent import MerchantAgent, matches_attributes
from common.schemas import Item, Offer, ShoppingIntent
from stores.catalog_data import STORES

STORES_DIR = Path(__file__).parent.parent / "stores"


@pytest.fixture
def store_dbs(tmp_path):
    """Temporary copies of the three store databases: agent tests write here, never to the real ones."""
    for store in STORES:
        shutil.copy(STORES_DIR / f"store_{store}.db", tmp_path / f"store_{store}.db")
    return tmp_path


@pytest.mark.parametrize("product_attributes, wanted, expected", [
    ({"color": "black"}, {"color": "black"}, True),     # same colour
    ({"color": "white"}, {"color": "black"}, False),    # wrong colour
    ({"length": "1m"},   {"color": "black"}, False),    # product has no colour at all
    ({"color": "white"}, {},                 True),     # user wants nothing special
])

def test_matches_attributes(product_attributes, wanted, expected):
    assert matches_attributes(product_attributes, wanted) is expected       # check matches_attributes gives the expected answer

@pytest.mark.anyio
async def test_get_offers_black_mouse_store_b():
    item = Item(query="mouse", attributes={"color": "black"})
    offers = await MerchantAgent("b").get_offers(item)
    ids = [offer.product_id for offer in offers]
    assert sorted(ids) == ["B-101", "B-201"]

@pytest.mark.anyio
async def test_offer_is_normalized_with_landed_cost():
    item = Item(query="mouse", quantity=2, attributes={"color": "black"})
    offers = await MerchantAgent("b").get_offers(item)
    offer = [o for o in offers if o.product_id == "B-101"][0]     # pick B-101 out of the list
    assert offer.store == "b"
    assert offer.quantity == 2
    assert offer.unit_price == Decimal("18.00")
    assert offer.shipping == Decimal("9.40")
    assert offer.tax == Decimal("0")
    assert offer.landed_cost == Decimal("45.40")

@pytest.mark.anyio
async def test_get_offers_returns_empty_list_on_timeout():
    item = Item(query="mouse")
    offers = await MerchantAgent("b", timeout=0.01).get_offers(item)
    assert offers == []

@pytest.mark.anyio
@pytest.mark.parametrize("store", STORES)
async def test_every_agent_returns_offers_for_an_intent(store):
    intent = ShoppingIntent(items=[
        Item(query="mouse"),
        Item(query="usb", quantity=2),
    ])
    agent = MerchantAgent(store)
    for item in intent.items:
        offers = await agent.get_offers(item)
        assert len(offers) > 0
        for offer in offers:
            assert isinstance(offer, Offer)                         # this offer is a real Offer object
            assert offer.store == store

@pytest.mark.anyio
async def test_requote_unchanged_store_gives_same_offer():
    item = Item(query="mouse", quantity=2, attributes={"color": "black"})
    agent = MerchantAgent("b")
    [offer] = [o for o in await agent.get_offers(item) if o.product_id == "B-101"]

    fresh = await agent.requote(offer)

    assert fresh == offer


@pytest.mark.anyio
async def test_requote_unknown_product_gives_none():
    item = Item(query="mouse", attributes={"color": "black"})
    agent = MerchantAgent("b")
    [offer] = [o for o in await agent.get_offers(item) if o.product_id == "B-101"]

    gone = offer.model_copy(update={"product_id": "B-999"})

    assert await agent.requote(gone) is None


@pytest.mark.anyio
async def test_requote_returns_none_on_timeout():
    item = Item(query="mouse", attributes={"color": "black"})
    [offer] = [o for o in await MerchantAgent("b").get_offers(item) if o.product_id == "B-101"]

    assert await MerchantAgent("b", timeout=0.01).requote(offer) is None


async def black_mouse_offer_b():
    """Store B's black mouse B-101, as the agent offers it."""
    item = Item(query="mouse", attributes={"color": "black"})
    [offer] = [o for o in await MerchantAgent("b").get_offers(item) if o.product_id == "B-101"]
    return offer


@pytest.mark.stripe
@pytest.mark.anyio
async def test_authorize_reserves_the_approved_total(store_dbs):
    offer = await black_mouse_offer_b()

    reply = await MerchantAgent("b", db_dir=store_dbs).authorize(offer, "test-token")

    assert reply["status"] == "authorized"
    assert reply["total"] == str(offer.landed_cost)
    with sqlite3.connect(store_dbs / "store_b.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 1    # written to the copy


@pytest.mark.stripe
@pytest.mark.anyio
async def test_authorize_declined_card_gives_error(store_dbs):
    offer = await black_mouse_offer_b()

    reply = await MerchantAgent("b", db_dir=store_dbs).authorize(offer, "test-token", "pm_card_chargeDeclined")

    assert "declined" in reply["error"]


@pytest.mark.stripe
@pytest.mark.anyio
async def test_capture_after_authorize_pays(store_dbs):
    agent = MerchantAgent("b", db_dir=store_dbs)
    order = await agent.authorize(await black_mouse_offer_b(), "test-token")

    reply = await agent.capture(order["order_id"])

    assert reply["status"] == "paid"


@pytest.mark.stripe
@pytest.mark.anyio
async def test_cancel_after_authorize_releases(store_dbs):
    agent = MerchantAgent("b", db_dir=store_dbs)
    order = await agent.authorize(await black_mouse_offer_b(), "test-token")

    reply = await agent.cancel(order["order_id"])

    assert reply["status"] == "cancelled"
