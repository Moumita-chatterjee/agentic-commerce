"""Small helpers shared by several test files."""

import time
from decimal import Decimal

from common.approval_tokens import sign_approval
from common.schemas import Cart
from orchestrator.approval import approve, offer_token


def store_cart_token(store, cart, expires=None):
    """A valid signed approval token for a cart made with stores.server.create_cart (D18)."""
    lines = [(line["product_id"], line["quantity"]) for line in cart["lines"]]
    total_cents = int((Decimal(cart["total"]) * 100).quantize(Decimal("1")))
    return sign_approval(store, lines, total_cents, "test-approval",
                         int(time.time()) + 600 if expires is None else expires)


def token_for_offer(offer):
    """A valid signed approval token for one offer, as the orchestrator would make it."""
    return offer_token(offer, approve(Cart(offers=[offer])))
