"""Deterministic constraint checks: plain Python, no LLM (M4)."""

from common.schemas import Budget, Offer


def within_budget(offer: Offer, budget: Budget | None) -> bool:
    """True if the offer's landed cost fits the budget; no budget always fits."""
    if budget is None:
        return True
    if budget.scope == "per_item":
        return offer.landed_cost <= budget.amount * offer.quantity
    return offer.landed_cost <= budget.amount
