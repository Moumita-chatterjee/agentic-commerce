"""Approval gate (M5): payment only for the exact cart the user approved."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from common.approval_tokens import sign_approval
from common.schemas import Cart, Offer, StrictModel
from orchestrator.audit import audit

APPROVAL_TTL = timedelta(minutes=15)      # after this, the stores refuse the approval: approve again (D18)


class Approval(StrictModel):
    """What the user said yes to: this cart id, with this exact content, at this time."""
    cart_id: str
    content_hash: str
    approved_at: datetime


def approve(cart: Cart) -> Approval:
    """Record the user's yes for this cart as it is right now."""
    approval = Approval(cart_id=cart.cart_id, content_hash=cart.content_hash,
                        approved_at=datetime.now(timezone.utc))
    audit("decision", kind="approval", cart_id=cart.cart_id, content_hash=cart.content_hash, total=cart.total,
          offers=[f"{offer.store}:{offer.product_id}x{offer.quantity}" for offer in cart.offers])
    return approval


def offer_token(offer: Offer, approval: Approval) -> str:
    """The signed token that lets this offer's store reserve exactly this offer (D18)."""
    expires = int((approval.approved_at + APPROVAL_TTL).timestamp())
    total_cents = int((offer.landed_cost * 100).quantize(Decimal("1")))
    return sign_approval(offer.store, [(offer.product_id, offer.quantity)], total_cents,
                         approval.content_hash, expires)


def check_approval(approval: Approval | None, cart: Cart) -> list[str]:
    """Problems that block payment of this cart; empty means the approval is valid."""
    if approval is None:
        return ["This cart has not been approved."]
    problems = []
    if approval.cart_id != cart.cart_id:
        problems.append("The approval is for a different cart.")
    if approval.content_hash != cart.content_hash:
        problems.append("The cart has changed since you approved it.")
    return problems


WATCHED = {"unit_price": "price", "shipping": "shipping", "delivery_date": "arrives"}


def describe_changes(old: Offer, new: Offer) -> list[str]:
    """What changed for one offer since approval, in words the user understands."""
    label = f"{old.name} [store {old.store.upper()}]"
    changes = [f"{label}: {word} {getattr(old, field)} → {getattr(new, field)}"
               for field, word in WATCHED.items()
               if getattr(old, field) != getattr(new, field)]
    if not new.in_stock:
        changes.append(f"{label}: now out of stock")
    return changes


async def recheck_cart(cart: Cart, approval: Approval | None, agents) -> list[str]:
    """Ask the stores again; problems that block payment, empty means OK to pay."""
    by_store = {agent.store: agent for agent in agents}
    fresh = await asyncio.gather(*(by_store[offer.store].requote(offer) for offer in cart.offers))
    problems = []
    for old, new in zip(cart.offers, fresh):
        if new is None:
            problems.append(f"Store {old.store.upper()} could not confirm {old.name}.")
        else:
            problems.extend(describe_changes(old, new))
    if not problems:
        problems = check_approval(approval, Cart(cart_id=cart.cart_id, offers=fresh))
    audit("decision", kind="recheck", cart_id=cart.cart_id, ok=not problems, problems=problems)
    return problems
