"""Deterministic constraint checks: plain Python, no LLM (M4)."""

from datetime import date

from common.schemas import Budget, Offer, ShoppingIntent


def within_budget(offer: Offer, budget: Budget | None) -> bool:
    """True if the offer's landed cost fits the budget; no budget always fits."""
    if budget is None:
        return True
    if budget.scope == "per_item":
        return offer.landed_cost <= budget.amount * offer.quantity
    return offer.landed_cost <= budget.amount


def meets_deadline(offer: Offer, deadline: date | None) -> bool:
    """True if the offer arrives on or before the deadline; no deadline always fits."""
    if deadline is None:
        return True
    return offer.delivery_date <= deadline


def check_offer(offer: Offer, intent: ShoppingIntent) -> list[str]:
    """Return the reasons an offer fails the user's constraints; an empty list means it passes."""
    reasons = []
    if not offer.in_stock:
        reasons.append("out of stock")
    if not within_budget(offer, intent.budget):
        reasons.append("over budget")
    if not meets_deadline(offer, intent.deadline):
        reasons.append("arrives too late")
    return reasons


def split_offers(offers: list[Offer], intent: ShoppingIntent) -> tuple[list[Offer], list[tuple[Offer, list[str]]]]:
    """Separate offers that pass every constraint from those that fail, keeping each one's reasons."""
    valid = []
    rejected = []
    for offer in offers:
        reasons = check_offer(offer, intent)
        if reasons:
            rejected.append((offer, reasons))
        else:
            valid.append(offer)
    return valid, rejected
