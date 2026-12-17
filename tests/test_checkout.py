"""End-to-end checkout (M5 #8): real store servers on DB copies, real Stripe test mode, no LLM."""

import asyncio
import sqlite3

import pytest

from agents.merchant_agent import MerchantAgent
from common.schemas import ShoppingIntent
from orchestrator.approval import approve, recheck_cart
from orchestrator.orchestrator import build_cart, find_offers
from orchestrator.payment import authorize_all, capture_all
from stores.catalog_data import STORES

pytestmark = pytest.mark.stripe          # every test in this file calls Stripe


def agents_for(store_dbs):
    """One real MerchantAgent per store, all using the temporary DB copies."""
    return [MerchantAgent(store, db_dir=store_dbs) for store in STORES]


def mouse_and_keyboard_cart(agents):
    """The balanced cart from the CLI demo: mouse from store B, keyboard from store C."""
    intent = ShoppingIntent(items=[{"query": "mouse"}, {"query": "keyboard"}], priority="balanced")
    return build_cart(asyncio.run(find_offers(intent, agents)))


def order_statuses(store_dbs, store):
    with sqlite3.connect(store_dbs / f"store_{store}.db") as conn:
        return [row[0] for row in conn.execute("SELECT status FROM orders")]


def test_successful_payment(store_dbs):
    agents = agents_for(store_dbs)
    cart = mouse_and_keyboard_cart(agents)
    approval = approve(cart)

    assert asyncio.run(recheck_cart(cart, approval, agents)) == []
    reserved, failed = asyncio.run(authorize_all(cart, approval, agents))
    results = asyncio.run(capture_all(reserved, agents))

    assert failed == []
    assert [reply["status"] for _, reply in results] == ["paid", "paid"]
    assert order_statuses(store_dbs, "b") == ["paid"]
    assert order_statuses(store_dbs, "c") == ["paid"]
