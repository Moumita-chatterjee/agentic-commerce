"""Guardrails (M6): safety checks in plain code, independent of the LLM.

An LLM reads text we don't control (the user's request, store data), so it can be fooled.
These checks are ordinary Python: no prompt can talk its way past them.
"""

from decimal import Decimal

from orchestrator.audit import audit

SPENDING_CAP = Decimal("1000")     # EUR per purchase, all stores together; changed only in code (D17)


# Limits per request (M6): every loop and every LLM call has an upper bound.
MAX_ITEMS_PER_REQUEST = 5          # each item = a search at every store + one LLM explanation
MAX_PRODUCTS_PER_SEARCH = 10       # each product looked at = 2 more tool calls (stock, shipping)
MAX_TOOL_CALLS_PER_AGENT = 150     # backstop: 5 items x (1 search + 10 x 2) = 105 calls fits easily
LLM_TIMEOUT_SECONDS = 30           # one LLM call; the intent parser retries at most once

# The only store tools our agents may call (anything else a store offers is refused).
STORE_TOOLS = frozenset({"search_products", "get_product_details", "check_inventory", "get_shipping_quote",
                         "create_cart", "checkout", "capture_payment", "cancel_payment"})
# The only tool the LLM may "call": recording the parsed intent, which has no side effects.
LLM_TOOLS = frozenset({"record_intent"})


class GuardrailError(Exception):
    """An action was blocked by a guardrail."""


MAX_STORE_TEXT = 80                 # characters of store-written text an LLM may see per field
MAX_STORE_ATTRIBUTES = 8


def clean_store_text(text, limit: int = MAX_STORE_TEXT) -> str:
    """Store-written text made safe to show an LLM as data: one line, printable, short.
    Long text is where planted instructions hide; a product name never needs more."""
    text = "".join(ch for ch in " ".join(str(text).split()) if ch.isprintable())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def clean_store_attributes(attributes: dict) -> dict:
    """At most a few attributes, each key and value cleaned like any store text."""
    return {clean_store_text(key, 30): clean_store_text(value, 30)
            for key, value in list(attributes.items())[:MAX_STORE_ATTRIBUTES]}


def check_store_tool(name: str) -> None:
    """Refuse any store tool that is not on the allowlist."""
    if name not in STORE_TOOLS:
        audit("guardrail", rule="store_tool_allowlist", tool=name)
        raise GuardrailError(f"Tool {name!r} is not on the store tool allowlist.")


def check_llm_tool(name: str) -> None:
    """Refuse any tool call from the LLM other than the ones it is allowed to make."""
    if name not in LLM_TOOLS:
        audit("guardrail", rule="llm_tool_allowlist", tool=name)
        raise GuardrailError(f"The LLM asked for tool {name!r}, which it is not allowed to use.")


def spending_cap_problem(total: Decimal) -> str | None:
    """A reason to refuse if the total is over the hard cap, else None."""
    if total > SPENDING_CAP:
        return f"The total {total} EUR is over the {SPENDING_CAP} EUR spending cap."
    return None
