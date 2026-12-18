"""Guardrails (M6): safety checks in plain code, independent of the LLM.

An LLM reads text we don't control (the user's request, store data), so it can be fooled.
These checks are ordinary Python: no prompt can talk its way past them.
"""

from decimal import Decimal

SPENDING_CAP = Decimal("1000")     # EUR per purchase, all stores together; changed only in code (D17)


# The only store tools our agents may call (anything else a store offers is refused).
STORE_TOOLS = frozenset({"search_products", "get_product_details", "check_inventory", "get_shipping_quote",
                         "create_cart", "checkout", "capture_payment", "cancel_payment"})
# The only tool the LLM may "call": recording the parsed intent, which has no side effects.
LLM_TOOLS = frozenset({"record_intent"})


class GuardrailError(Exception):
    """An action was blocked by a guardrail."""


def check_store_tool(name: str) -> None:
    """Refuse any store tool that is not on the allowlist."""
    if name not in STORE_TOOLS:
        raise GuardrailError(f"Tool {name!r} is not on the store tool allowlist.")


def check_llm_tool(name: str) -> None:
    """Refuse any tool call from the LLM other than the ones it is allowed to make."""
    if name not in LLM_TOOLS:
        raise GuardrailError(f"The LLM asked for tool {name!r}, which it is not allowed to use.")


def spending_cap_problem(total: Decimal) -> str | None:
    """A reason to refuse if the total is over the hard cap, else None."""
    if total > SPENDING_CAP:
        return f"The total {total} EUR is over the {SPENDING_CAP} EUR spending cap."
    return None
