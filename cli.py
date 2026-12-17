"""Command-line demo: type a shopping request, see ranked, constraint-checked offers (M4)."""

import asyncio
import textwrap

from agents.merchant_agent import create_agents
from orchestrator.approval import approve, recheck_cart
from orchestrator.constraints import cart_within_budget
from orchestrator.explainer import explain_top_offers
from orchestrator.intent_parser import IntentParseError, IntentRejected, NeedsClarification, parse_intent
from orchestrator.orchestrator import build_cart, explain_no_offers, find_offers

TOP_N = 3                 # how many offers to show per item


def offer_label(offer):
    """Product name with its attributes, e.g. 'Wireless Mouse M185 (color: white)'."""
    details = ", ".join(f"{key}: {value}" for key, value in offer.attributes.items())
    return f"{offer.name} ({details})" if details else offer.name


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
    answer = input(f"\nApprove this cart for {cart.total} EUR? [y/N] ").strip().lower()
    if answer not in ("y", "yes"):
        print("Not approved. Nothing was bought.")
        return None
    return approve(cart)


def handle(text):
    """Turn one request into printed recommendations."""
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
    print("Payment blocked: please search again." if problems else "✓ Nothing changed. Ready to pay.")


def main():
    print("Type a shopping request (press Enter on an empty line to quit).")
    while True:
        text = input("\n> ").strip()
        if not text:
            break
        handle(text)


if __name__ == "__main__":
    main()
