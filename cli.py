"""Command-line demo: type a shopping request, see ranked, constraint-checked offers (M4)."""

import asyncio
import os
import textwrap
from decimal import Decimal

from agents.merchant_agent import create_agents
from common.labels import offer_label
from orchestrator.approval import approve, recheck_cart
from orchestrator.audit import audit, new_request
from orchestrator.constraints import cart_within_budget
from orchestrator.explainer import explain_top_offers
from orchestrator.guardrails import spending_cap_problem
from orchestrator.intent_parser import IntentParseError, IntentRejected, NeedsClarification, parse_intent
from orchestrator.orchestrator import build_cart, explain_no_offers, find_offers
from orchestrator.payment import authorize_all, cancel_all, capture_all

TOP_N = 3                 # how many offers to show per item
DECLINED_CARD = "pm_card_chargeDeclined"   # Stripe test card that is always declined


def demo_payment_methods():
    """DEMO_DECLINE_STORE=c makes store C use Stripe's always-declined test card (to demo a partial failure)."""
    store = os.getenv("DEMO_DECLINE_STORE", "").strip().lower()
    return {store: DECLINED_CARD} if store else {}


def ask_yes(question):
    """Only an explicit 'y' or 'yes' counts; Enter or anything else is no."""
    return input(question).strip().lower() in ("y", "yes")


def show_offer(offer, rank=None):
    """Print one offer on one line, with the landed cost broken down (and its rank, if given)."""
    prefix = f"{rank}. " if rank else ""
    print(f"  {prefix}{offer_label(offer)} [store {offer.store.upper()}]  {offer.landed_cost} EUR "
          f"({offer.unit_price} x {offer.quantity} + {offer.shipping} shipping), arrives {offer.delivery_date}")


def show_cart(cart, budget):
    """Print the cart: one line per offer, the total and the total-budget check."""
    print("\nYour cart:")
    for offer in cart.offers:
        show_offer(offer)
    print(f"  Total: {cart.total} EUR")
    cap = spending_cap_problem(cart.total)
    if cap:
        print(f"  ✗ {cap}")
    if budget is None or budget.scope == "per_item":
        return
    if cart_within_budget(cart.offers, budget):
        print(f"  ✓ within your {budget.amount} EUR total budget")
    else:
        print(f"  ✗ over your {budget.amount} EUR total budget by {cart.total - budget.amount} EUR")


def ask_approval(cart, budget):
    """Ask the user; only an explicit yes approves. Returns an Approval or None."""
    if not cart_within_budget(cart.offers, budget):
        print("\nThis cart is over your budget, so it can't be approved.")
        return None
    if spending_cap_problem(cart.total):
        print("\nThis cart is over the spending cap, so it can't be approved.")
        return None
    if not ask_yes(f"\nApprove this cart for {cart.total} EUR? [y/N] "):
        print("Not approved. Nothing was bought.")
        return None
    return approve(cart)


def pay(cart, approval, agents):
    """Reserve, then capture, every offer (D15); on partial failure the user decides."""
    print("Reserving payment...")
    reserved, failed = asyncio.run(authorize_all(cart, approval, agents, demo_payment_methods()))
    for offer, _ in reserved:
        print(f"  ✓ {offer_label(offer)} [store {offer.store.upper()}]  {offer.landed_cost} EUR reserved")
    for offer, reason in failed:
        print(f"  ✗ {offer_label(offer)} [store {offer.store.upper()}]  {reason}")

    if not reserved:                                                     # everything failed
        print("Payment failed. Nothing was charged.")
        return
    if failed:                                                           # some failed: the user decides
        rest = sum((offer.landed_cost for offer, _ in reserved), Decimal("0"))
        if not ask_yes(f"\nBuy the rest anyway for {rest} EUR? [y/N] "):
            asyncio.run(cancel_all(reserved, agents))
            print("Cancelled. Nothing was charged.")
            return

    results = asyncio.run(capture_all(reserved, agents))                 # all reserved, or the user said yes
    for offer, reply in results:
        if "error" in reply:
            print(f"  ✗ {offer_label(offer)}: {reply['error']} (not charged)")
        else:
            print(f"  ✓ {offer_label(offer)} [store {offer.store.upper()}]  {offer.landed_cost} EUR paid")


def handle(text):
    """Turn one request into printed recommendations."""
    new_request()
    audit("request", channel="cli", text=text)
    try:
        intent = parse_intent(text)
    except NeedsClarification as error:
        for question in error.questions:
            print(f"? {question}")
        return
    except IntentRejected as error:
        for problem in error.problems:
            print(f"✗ {problem}")
        return
    except IntentParseError:
        print("Sorry, I couldn't understand that. Please rephrase your request.")
        return
    agents = create_agents()
    results = asyncio.run(find_offers(intent, agents))
    for result in results:
        print(f"\n{result.item.quantity} x {result.item.query}")
        if not result.valid:
            print("  " + explain_no_offers(result))
            continue
        for rank, offer in enumerate(result.valid[:TOP_N], start=1):
            show_offer(offer, rank)
        explanation = explain_top_offers(result.item, result.valid[:TOP_N], intent.priority)
        if explanation:
            print(textwrap.fill(explanation, width=90, initial_indent="  → ", subsequent_indent="    "))
    cart = build_cart(results)
    if not cart:
        return
    show_cart(cart, intent.budget)
    approval = ask_approval(cart, intent.budget)
    if approval is None:
        return
    print("Re-checking with the stores...")
    problems = asyncio.run(recheck_cart(cart, approval, agents))
    for problem in problems:
        print(f"✗ {problem}")
    if problems:
        print("Payment blocked: please search again.")
        return
    print("✓ Nothing changed.")
    pay(cart, approval, agents)


def main():
    print("Type a shopping request (press Enter on an empty line to quit).")
    while True:
        text = input("\n> ").strip()
        if not text:
            break
        handle(text)


if __name__ == "__main__":
    main()
