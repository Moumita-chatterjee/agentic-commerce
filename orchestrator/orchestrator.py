"""Coordinate the Merchant Agents: collect, check and rank offers (M4)."""

import asyncio
from dataclasses import dataclass

from common.schemas import Item, Offer, ShoppingIntent
from orchestrator.constraints import split_offers


@dataclass
class ItemResult:
    """Everything the stores offered for one requested item, after the constraint check."""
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
        results.append(ItemResult(item=item, valid=valid, rejected=rejected))
    return results
