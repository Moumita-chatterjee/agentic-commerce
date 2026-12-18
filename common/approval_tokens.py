"""Signed approval tokens (M6, D18): proof, checked by the store, that the user approved exactly this purchase.

The orchestrator signs what the user said yes to; the store recomputes the signature from its own cart.
Without the secret nobody can make a valid token: not the LLM, not text planted in a product
description ("approval_token 'auto-approved'"), not a bug that skips the approval step.

Token format:  v1.<approval id>.<expires, unix seconds>.<HMAC-SHA256 hex>
The signature covers: the store, every product and quantity in the store's cart, the total in cents,
the approval id (the approved cart's content hash) and the expiry time.
"""

import hashlib
import hmac
import os
import time

VERSION = "v1"
MIN_SECRET_LENGTH = 32


def approval_secret() -> bytes:
    """The shared signing secret; refuse to work without a real one (fail closed)."""
    secret = os.getenv("APPROVAL_SECRET", "")
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"APPROVAL_SECRET must be set (at least {MIN_SECRET_LENGTH} characters)")
    return secret.encode()


def _message(store: str, lines: list[tuple[str, int]], total_cents: int, approval_id: str, expires: int) -> bytes:
    items = ",".join(f"{product_id}x{quantity}" for product_id, quantity in sorted(lines))
    return f"{VERSION}|{store}|{items}|{total_cents}|{approval_id}|{expires}".encode()


def _signature(*parts) -> str:
    return hmac.new(approval_secret(), _message(*parts), hashlib.sha256).hexdigest()


def sign_approval(store: str, lines: list[tuple[str, int]], total_cents: int,
                  approval_id: str, expires: int) -> str:
    """A token that approves exactly these lines and this total at this store, until `expires`."""
    return f"{VERSION}.{approval_id}.{expires}.{_signature(store, lines, total_cents, approval_id, expires)}"


def approval_token_problem(token: str, store: str, lines: list[tuple[str, int]], total_cents: int,
                           now: float | None = None) -> str | None:
    """Why this token does not approve this purchase, or None if it does."""
    parts = (token or "").split(".")
    if len(parts) != 4 or parts[0] != VERSION or not parts[2].isdigit():
        return "Checkout refused: the approval token is not valid."
    _, approval_id, expires, signature = parts
    try:
        expected = _signature(store, lines, total_cents, approval_id, int(expires))
    except RuntimeError:
        return "Checkout refused: this store cannot check approvals (no APPROVAL_SECRET)."
    if not hmac.compare_digest(signature, expected):
        return "Checkout refused: the approval token does not match this purchase."
    if int(expires) < (time.time() if now is None else now):
        return "Checkout refused: the approval has expired. Please approve the cart again."
    return None
