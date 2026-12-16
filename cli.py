"""Command-line demo: type a shopping request, see ranked, constraint-checked offers (M4)."""

import asyncio
import textwrap
from decimal import Decimal

from agents.merchant_agent import create_agents
from orchestrator.constraints import cart_within_budget
from orchestrator.explainer import explain_top_offers
from orchestrator.intent_parser import IntentParseError, IntentRejected, NeedsClarification, parse_intent
from orchestrator.orchestrator import explain_no_offers, find_offers

TOP_N = 3                 # how many offers to show per item


def offer_label(offer):
    """Product name with its attributes, e.g. 'Wireless Mouse M185 (color: white)'."""
    details = ", ".join(f"{key}: {value}" for key, value in offer.attributes.items())
    return f"{offer.name} ({details})" if details else offer.name


def show_offer(rank, offer):
    """Print one offer on one line, with the landed cost broken down."""
    print(f"  {rank}. {offer_label(offer)} [store {offer.store.upper()}]  {offer.landed_cost} EUR "
          f"({offer.unit_price} x {offer.quantity} + {offer.shipping} shipping), arrives {offer.delivery_date}")


def show_cart(results, budget):
    """Print the top pick for each item and the cart total."""
    picks = [result.valid[0] for result in results]
    total = sum((offer.landed_cost for offer in picks), Decimal("0"))
    print("\nYour cart:")
    for offer in picks:
        print(f"  {offer_label(offer)} [store {offer.store.upper()}]  {offer.landed_cost} EUR")
    print(f"  Total: {total} EUR")
    if budget is None or budget.scope == "per_item":
        return
    if cart_within_budget(picks, budget):
        print(f"  ✓ within your {budget.amount} EUR total budget")
    else:
        print(f"  ✗ over your {budget.amount} EUR total budget by {total - budget.amount} EUR")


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
    results = asyncio.run(find_offers(intent, create_agents()))
    for result in results:
        print(f"\n{result.item.quantity} x {result.item.query}")
        if not result.valid:
            print("  " + explain_no_offers(result))
            continue
        for rank, offer in enumerate(result.valid[:TOP_N], start=1):
            show_offer(rank, offer)
        explanation = explain_top_offers(result.item, result.valid[:TOP_N], intent.priority)
        if explanation:
            print(textwrap.fill(explanation, width=90, initial_indent="  → ", subsequent_indent="    "))
    if all(result.valid for result in results):
        show_cart(results, intent.budget)


def main():
    print("Type a shopping request (press Enter on an empty line to quit).")
    while True:
        text = input("\n> ").strip()
        if not text:
            break
        handle(text)


if __name__ == "__main__":
    main()
