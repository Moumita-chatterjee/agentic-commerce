"""Card details form for the web UI (D16, option B): Stripe Elements, so the card number never reaches our code."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def publishable_key() -> str:
    """The Stripe publishable key, only if it is a test key (the browser half of the sk_test_ key)."""
    key = os.getenv("STRIPE_PUBLISHABLE_KEY", "")
    if not key.startswith("pk_test_"):
        raise RuntimeError("STRIPE_PUBLISHABLE_KEY must be a Stripe test key (pk_test_...)")
    return key
