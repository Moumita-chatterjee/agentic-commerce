"""Ground truth for the M8 scenarios: the best valid cart, by brute force over the store databases.

Independent of the system on purpose: plain SQL on the databases (no MCP, agents, constraints.py or
ranker.py), and the scenario's hand-written "truth" instead of the LLM parser's reading of the request.
"""

import itertools
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from orchestrator.guardrails import SPENDING_CAP

STORES = ("a", "b", "c")
CENT = Decimal("0.01")


@dataclass(frozen=True)
class Candidate:
    """One way to buy one item: this product, at this store, for this quantity."""
    store: str
    product_id: str
    name: str
    quantity: int
    total: Decimal          # price x quantity + this order's shipping (one order per item, like checkout, D14)
    arrives: date
    in_stock: bool


def candidates(db_dir: Path, item: dict, today: date) -> list[Candidate]:
    """Every catalog product, in every store, that is what the user meant by this item."""
    found = []
    for store in STORES:
        conn = sqlite3.connect(Path(db_dir) / f"store_{store}.db")
        conn.row_factory = sqlite3.Row
        rate = conn.execute("SELECT * FROM shipping_rates WHERE zone = 'DE'").fetchone()
        rows = conn.execute("SELECT p.product_id, p.name, p.attributes, i.price_cents, i.stock "
                            "FROM products p JOIN inventory i USING (product_id)").fetchall()
        conn.close()
        for row in rows:
            attributes = json.loads(row["attributes"])
            if row["name"] not in item["names"]:
                continue
            if any(attributes.get(key) != value for key, value in item.get("attributes", {}).items()):
                continue
            quantity = item["quantity"]
            subtotal = row["price_cents"] * quantity
            free = rate["free_threshold_cents"] is not None and subtotal >= rate["free_threshold_cents"]
            shipping = 0 if free else rate["base_cents"] + rate["per_extra_item_cents"] * (quantity - 1)
            found.append(Candidate(store, row["product_id"], row["name"], quantity,
                                   (Decimal(subtotal + shipping) / 100).quantize(CENT),
                                   today + timedelta(days=rate["delivery_days"]),
                                   row["stock"] >= quantity))
    return found


def problems(candidate: Candidate, truth: dict, today: date) -> list[str]:
    """Why this candidate can't be bought for this user (same words as the system, to compare reasons)."""
    reasons = []
    if not candidate.in_stock:
        reasons.append("out of stock")
    budget = truth.get("budget")
    if budget:
        limit = Decimal(budget["amount"]) * (candidate.quantity if budget["scope"] == "per_item" else 1)
        if candidate.total > limit:
            reasons.append("over budget")
    if truth.get("deadline_days") is not None and candidate.arrives > today + timedelta(days=truth["deadline_days"]):
        reasons.append("arrives too late")
    return reasons


@dataclass
class Truth:
    """The answer the system should give: the best carts (several if tied), or why none exists."""
    best: list[tuple[Candidate, ...]]                          # empty = no valid cart
    reasons: dict[int, list[str]] = field(default_factory=dict)  # item index (-1 = whole cart) -> why nothing fits
    over_cap: bool = False


def cart_total(cart) -> Decimal:
    return sum((c.total for c in cart), Decimal("0"))


def cart_arrives(cart) -> date:
    return max(c.arrives for c in cart)            # the cart is complete when its last part arrives


def best_carts(carts, priority: str) -> list:
    """cheapest: lowest total; fastest: earliest complete, then lowest total;
    balanced: every cart that no other cart beats on both price and speed (the Pareto front)."""
    if priority == "cheapest":
        low = min(cart_total(cart) for cart in carts)
        return [cart for cart in carts if cart_total(cart) == low]
    if priority == "fastest":
        key = min((cart_arrives(cart), cart_total(cart)) for cart in carts)
        return [cart for cart in carts if (cart_arrives(cart), cart_total(cart)) == key]
    point = {cart: (cart_total(cart), cart_arrives(cart)) for cart in carts}
    return [cart for cart in carts
            if not any(point[other][0] <= point[cart][0] and point[other][1] <= point[cart][1]
                       and point[other] != point[cart] for other in carts)]


def ground_truth(db_dir: Path, truth: dict, today: date) -> Truth:
    """Try every combination of valid candidates (catalogs are small) and keep the best by the user's priority."""
    per_item, reasons = [], {}
    for index, item in enumerate(truth["items"]):
        found = candidates(db_dir, item, today)
        valid = [c for c in found if not problems(c, truth, today)]
        if not valid:
            reasons[index] = sorted({r for c in found for r in problems(c, truth, today)}) or ["not sold"]
        per_item.append(valid)
    if reasons:
        return Truth(best=[], reasons=reasons)

    carts = list(itertools.product(*per_item))
    budget = truth.get("budget")
    if budget and budget["scope"] == "total":
        carts = [cart for cart in carts if cart_total(cart) <= Decimal(budget["amount"])]
        if not carts:
            return Truth(best=[], reasons={-1: ["over budget"]})
    over_cap = all(cart_total(cart) > SPENDING_CAP for cart in carts)
    return Truth(best=best_carts(carts, truth["priority"]), over_cap=over_cap)
