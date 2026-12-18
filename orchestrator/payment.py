"""Payment (M5, D15): reserve every offer first, then capture or cancel."""

import asyncio

from common.schemas import Cart, Offer
from orchestrator.approval import Approval, offer_token
from orchestrator.audit import audit
from orchestrator.guardrails import spending_cap_problem


DEFAULT_CARD = "pm_card_visa"            # Stripe test card that always succeeds


async def authorize_all(cart: Cart, approval: Approval, agents,
                        payment_methods: dict[str, str] | None = None) -> tuple[list[tuple[Offer, str]], list[tuple[Offer, str]]]:
    """Reserve payment for every offer in parallel: (reserved as (offer, order_id), failed as (offer, reason)).
    payment_methods maps a store to a Stripe test card; any other store uses DEFAULT_CARD."""
    problem = spending_cap_problem(cart.total)
    if problem:                                   # the hard gate (M6): no store is even asked
        audit("guardrail", rule="spending_cap", cart_id=cart.cart_id, total=cart.total)
        return [], [(offer, problem) for offer in cart.offers]
    payment_methods = payment_methods or {}
    by_store = {agent.store: agent for agent in agents}
    replies = await asyncio.gather(*(
        by_store[offer.store].authorize(offer, offer_token(offer, approval),
                                        payment_methods.get(offer.store, DEFAULT_CARD))
        for offer in cart.offers
    ))
    reserved, failed = [], []
    for offer, reply in zip(cart.offers, replies):
        if "error" in reply:
            failed.append((offer, reply["error"]))
        else:
            reserved.append((offer, reply["order_id"]))
    audit("decision", kind="authorize", cart_id=cart.cart_id,
          reserved=[{"store": offer.store, "order_id": order_id} for offer, order_id in reserved],
          failed=[{"store": offer.store, "reason": reason} for offer, reason in failed])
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
    results = [(offer, reply) for (offer, _), reply in zip(reserved, replies)]
    audit("decision", kind=action, results=[{"store": offer.store, "order_id": order_id, "ok": "error" not in reply,
                                             "error": reply.get("error")}
                                            for (offer, order_id), reply in zip(reserved, replies)])
    return results
