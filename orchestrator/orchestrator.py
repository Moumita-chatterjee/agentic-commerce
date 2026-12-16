"""Coordinate the Merchant Agents: collect, check and rank offers (M4)."""

import asyncio
from collections import Counter
from dataclasses import dataclass

from common.schemas import Cart, Item, Offer, ShoppingIntent
from orchestrator.constraints import split_offers
from orchestrator.ranker import rank_offers


@dataclass
class ItemResult:
    """Everything the stores offered for one requested item, after the constraint check (valid: best first)."""
    item: Item
    valid: list[Offer]
    rejected: list[tuple[Offer, list[str]]]


async def gather_offers(item: Item, agents) -> list[Offer]:
    """Ask every store for offers on one item at the same time; return them in one list."""
    results = await asyncio.gather(*(agent.get_offers(item) for agent in agents))
    return [offer for store_offers in results for offer in store_offers]


async def find_offers(intent: ShoppingIntent, agents) -> list[ItemResult]:
    """For every item in the intent, gather offers from all stores and split them into valid and rejected."""
    all_offers = await asyncio.gather(*(gather_offers(item, agents) for item in intent.items))
    results = []
    for item, offers in zip(intent.items, all_offers):
        valid, rejected = split_offers(offers, intent)
        results.append(ItemResult(item=item, valid=rank_offers(valid, intent.priority), rejected=rejected))
    return results


def explain_no_offers(result: ItemResult) -> str:
    """Say why an item has no valid offer: nothing found, or how often each constraint failed."""
    name = result.item.query
    if not result.rejected:
        return f'No store has "{name}" matching your request.'
    counts = Counter(reason for _, reasons in result.rejected for reason in reasons)
    parts = [f"{reason} ({count})" for reason, count in counts.most_common()]
    return f'No offer for "{name}" meets your constraints ({len(result.rejected)} checked): ' + ", ".join(parts) + "."


def build_cart(results: list[ItemResult]) -> Cart | None:
    """The top pick of each item as one Cart, or None if some item has no valid offer."""
    if not all(result.valid for result in results):
        return None
    return Cart(offers=[result.valid[0] for result in results])
