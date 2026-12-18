"""Guardrails (M6): safety checks in plain code, independent of the LLM.

An LLM reads text we don't control (the user's request, store data), so it can be fooled.
These checks are ordinary Python: no prompt can talk its way past them.
"""

from decimal import Decimal

SPENDING_CAP = Decimal("1000")     # EUR per purchase, all stores together; changed only in code (D17)


class GuardrailError(Exception):
    """An action was blocked by a guardrail."""


def spending_cap_problem(total: Decimal) -> str | None:
    """A reason to refuse if the total is over the hard cap, else None."""
    if total > SPENDING_CAP:
        return f"The total {total} EUR is over the {SPENDING_CAP} EUR spending cap."
    return None
