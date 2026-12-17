"""Approval gate (M5): payment only for the exact cart the user approved."""

from datetime import datetime, timezone

from common.schemas import Cart, StrictModel


class Approval(StrictModel):
    """What the user said yes to: this cart id, with this exact content, at this time."""
    cart_id: str
    content_hash: str
    approved_at: datetime


def approve(cart: Cart) -> Approval:
    """Record the user's yes for this cart as it is right now."""
    return Approval(cart_id=cart.cart_id, content_hash=cart.content_hash,
                    approved_at=datetime.now(timezone.utc))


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
