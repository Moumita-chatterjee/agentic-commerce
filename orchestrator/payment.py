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


async def capture_all(reserved: list[tuple[Offer, str]], agents) -> list[tuple[Offer, dict]]:
    """Take the money for every reserved offer, in parallel: (offer, store reply) for each."""
    return await _finish_all(reserved, agents, "capture")


async def cancel_all(reserved: list[tuple[Offer, str]], agents) -> list[tuple[Offer, dict]]:
    """Release every reservation, in parallel: (offer, store reply) for each."""
    return await _finish_all(reserved, agents, "cancel")


async def _finish_all(reserved, agents, action):
    """Call agent.capture or agent.cancel for each reserved order at its own store."""
    by_store = {agent.store: agent for agent in agents}
    replies = await asyncio.gather(
        *(getattr(by_store[offer.store], action)(order_id) for offer, order_id in reserved)
    )
    return [(offer, reply) for (offer, _), reply in zip(reserved, replies)]
