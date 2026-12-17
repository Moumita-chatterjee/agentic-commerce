"""Payment (M5, D15): reserve every offer first, then capture or cancel."""

import asyncio

from common.schemas import Cart, Offer
from orchestrator.approval import Approval


async def authorize_all(cart: Cart, approval: Approval, agents) -> tuple[list[tuple[Offer, str]], list[tuple[Offer, str]]]:
    """Reserve payment for every offer in parallel: (reserved as (offer, order_id), failed as (offer, reason))."""
    by_store = {agent.store: agent for agent in agents}
    replies = await asyncio.gather(
        *(by_store[offer.store].authorize(offer, approval.content_hash) for offer in cart.offers)
    )
    reserved, failed = [], []
    for offer, reply in zip(cart.offers, replies):
        if "error" in reply:
            failed.append((offer, reply["error"]))
        else:
            reserved.append((offer, reply["order_id"]))
    return reserved, failed
