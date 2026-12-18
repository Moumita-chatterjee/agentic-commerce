"""End-to-end checkout (M5 #8): real store servers on DB copies, real Stripe test mode, no LLM."""

import asyncio
import sqlite3

import pytest
import stripe

import cli

from agents.merchant_agent import MerchantAgent, call_tool
from common.schemas import ShoppingIntent
from orchestrator.approval import approve, offer_token, recheck_cart
from orchestrator.orchestrator import build_cart, find_offers
from orchestrator.payment import authorize_all, capture_all
from stores.catalog_data import STORES
from stores.seed import to_cents
from stores.server import stripe_key

DECLINED_CARD = "pm_card_chargeDeclined"

pytestmark = pytest.mark.stripe          # every test in this file calls Stripe


def agents_for(store_dbs):
    """One real MerchantAgent per store, all using the temporary DB copies."""
    return [MerchantAgent(store, db_dir=store_dbs) for store in STORES]


def mouse_and_keyboard_cart(agents):
    """The balanced cart from the CLI demo: mouse from store B, keyboard from store C."""
    intent = ShoppingIntent(items=[{"query": "mouse"}, {"query": "keyboard"}], priority="balanced")
    return build_cart(asyncio.run(find_offers(intent, agents)))


def agent_for(agents, store):
    return next(agent for agent in agents if agent.store == store)


async def checkout_again(agent, store_cart_id, token, total):
    """Call the store's checkout tool directly for an existing store cart: a retry."""
    async with agent.open_session() as session:
        return await call_tool(session, "checkout", {
            "cart_id": store_cart_id, "approval_token": token, "expected_total": str(total)})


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


def test_declined_card_reserves_nothing(store_dbs):
    agents = agents_for(store_dbs)
    cart = mouse_and_keyboard_cart(agents)
    approval = approve(cart)

    reserved, failed = asyncio.run(
        authorize_all(cart, approval, agents, {"b": DECLINED_CARD, "c": DECLINED_CARD}))

    assert reserved == []
    assert all(reason.startswith("Payment declined") for _, reason in failed)
    assert order_statuses(store_dbs, "b") == [] and order_statuses(store_dbs, "c") == []


def test_retry_after_lost_answer_does_not_charge_twice(store_dbs):
    agents = agents_for(store_dbs)
    cart = mouse_and_keyboard_cart(agents)
    approval = approve(cart)
    mouse = cart.offers[0]
    assert mouse.store == "b"
    store_b = agent_for(agents, "b")

    token = offer_token(mouse, approval)
    first = asyncio.run(store_b.authorize(mouse, token))
    with sqlite3.connect(store_dbs / "store_b.db") as conn:
        conn.execute("DELETE FROM orders")                  # the answer was "lost": no order was saved
    retry = asyncio.run(checkout_again(store_b, first["cart_id"], token, mouse.landed_cost))

    assert retry["payment_intent_id"] == first["payment_intent_id"]      # Stripe gave back the SAME payment

    asyncio.run(store_b.capture(retry["order_id"]))
    asyncio.run(store_b.capture(retry["order_id"]))                     # and a capture retry
    intent = stripe.PaymentIntent.retrieve(first["payment_intent_id"], api_key=stripe_key())
    assert intent.amount_received == intent.amount == to_cents(mouse.landed_cost)     # taken exactly once


def test_price_change_after_approval_is_blocked_twice(store_dbs):
    agents = agents_for(store_dbs)
    cart = mouse_and_keyboard_cart(agents)
    approval = approve(cart)
    mouse = cart.offers[0]
    with sqlite3.connect(store_dbs / "store_b.db") as conn:              # the store raises the price by 1 EUR
        conn.execute("UPDATE inventory SET price_cents = price_cents + 100 WHERE product_id = ?",
                     (mouse.product_id,))

    problems = asyncio.run(recheck_cart(cart, approval, agents))         # guard 1: the re-check
    assert len(problems) == 1 and "price" in problems[0]

    reply = asyncio.run(agent_for(agents, "b").authorize(mouse, offer_token(mouse, approval)))   # guard 2: the store
    assert "differs from the approved" in reply["error"]
    assert order_statuses(store_dbs, "b") == []


def partial_failure_pay(store_dbs, monkeypatch, answer):
    """Run cli.pay with store C declining and `answer` typed at "Buy the rest anyway?"; return the prompts."""
    agents = agents_for(store_dbs)
    cart = mouse_and_keyboard_cart(agents)
    prompts = []
    monkeypatch.setenv("DEMO_DECLINE_STORE", "c")
    monkeypatch.setattr("builtins.input", lambda prompt: prompts.append(prompt) or answer)
    cli.pay(cart, approve(cart), agents)
    return cart, prompts


def test_partial_failure_user_says_no(store_dbs, monkeypatch, capsys):
    cart, prompts = partial_failure_pay(store_dbs, monkeypatch, "")           # Enter

    assert prompts == [f"\nBuy the rest anyway for {cart.offers[0].landed_cost} EUR? [y/N] "]
    assert "Cancelled. Nothing was charged." in capsys.readouterr().out
    assert order_statuses(store_dbs, "b") == ["cancelled"]
    assert order_statuses(store_dbs, "c") == []


def test_partial_failure_user_says_yes(store_dbs, monkeypatch, capsys):
    cart, prompts = partial_failure_pay(store_dbs, monkeypatch, "y")

    assert len(prompts) == 1
    assert "EUR paid" in capsys.readouterr().out
    assert order_statuses(store_dbs, "b") == ["paid"]
    assert order_statuses(store_dbs, "c") == []
