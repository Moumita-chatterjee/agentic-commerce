"""Coordinate the Merchant Agents: collect, check and rank offers (M4)."""

import asyncio

from common.schemas import Item, Offer


async def gather_offers(item: Item, agents) -> list[Offer]:
    """Ask every store for offers on one item at the same time; return them in one list."""
    results = await asyncio.gather(*(agent.get_offers(item) for agent in agents))
    return [offer for store_offers in results for offer in store_offers]
