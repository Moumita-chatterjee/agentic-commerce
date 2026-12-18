"""MCP server for one mock store.

Run from the project root:  python -m stores.server a
"""

import json
import logging
import os
import sqlite3
import sys
from decimal import Decimal
from pathlib import Path
from datetime import date,datetime, timedelta, timezone
from uuid import uuid4

import stripe
from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer

from common.approval_tokens import approval_token_problem
from stores.catalog_data import STORES
from stores.seed import to_cents

STORES_DIR = Path(__file__).parent
STORE_KEY = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in STORES else "a"
DB_DIR = Path(os.getenv("STORE_DB_DIR", STORES_DIR))      # tests point this at a temporary copy
DB_PATH = DB_DIR / f"store_{STORE_KEY}.db"

mcp = MCPServer(f"store_{STORE_KEY}")

load_dotenv(STORES_DIR.parent / ".env")      # the server is its own process: load the keys ourselves
logging.getLogger("stripe").setLevel(logging.WARNING)      # keep Stripe's per-request logs out of the CLI
logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=30)     # an authorized order nobody captured or cancelled by then is abandoned (M6)

def connect() -> sqlite3.Connection:
    """Open the store database; rows behave like dicts (row["name"])"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def stripe_key() -> str:
    """The Stripe secret key, only if it is a test key; refuse anything that could move real money."""
    key = os.getenv("STRIPE_SECRET_KEY", "")
    if not key.startswith("sk_test_"):
        raise RuntimeError("STRIPE_SECRET_KEY must be a Stripe test key (sk_test_...)")
    return key

def cents_to_price(cents: int) -> str:
    """Convert integer cents to a euro string with 2 decimals, e.g. 600 -> '6.00'."""
    return str((Decimal(cents) / 100).quantize(Decimal("0.01")))

@mcp.tool()
def get_product_details(product_id: str) -> dict:
    """Return full details for one product, including current price and stock"""
    product_id = product_id.strip()
    with connect() as conn:
        row = conn.execute(
            """
            SELECT products.*, inventory.price_cents, inventory.stock 
            FROM products
            JOIN inventory ON inventory.product_id = products.product_id
            WHERE products.product_id = ?
            """,
          (product_id,),
        ).fetchone()

    if row is None:
        return {"error":f"Product {product_id} not found"}

    return{
        "attributes": json.loads(row["attributes"]),
        "product_id": row["product_id"],
        "name": row["name"],
        "category": row["category"],
        "brand": row["brand"],
        "description": row["description"],
        "stock": row["stock"],
        "price": cents_to_price(row["price_cents"]),
        "currency": "EUR",
         
    }

@mcp.tool()
def search_products(query: str, category: str | None = None, max_price: Decimal | None = None) -> list[dict]:
    """Search products whose name contains the query, optionally within one category and maximum price in EUR."""
    query = query.strip()
    sql = """SELECT products.product_id, products.name, products.category, products.attributes, inventory.price_cents 
          FROM products 
          JOIN inventory ON inventory.product_id = products.product_id
          WHERE products.name LIKE ?"""
    params = [f"%{query}%"]

    if category is not None:
        sql += " AND products.category = ?"
        params.append(category)

    if max_price is not None:
        sql += " AND inventory.price_cents <= ?"
        params.append(to_cents(max_price))

    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()

    results = []
    for row in rows:
        results.append({
            "attributes": json.loads(row["attributes"]),
            "product_id": row["product_id"],
            "name": row["name"],
            "category": row["category"],
            "price": cents_to_price(row["price_cents"]),
            "currency": "EUR",

        })
    return results

@mcp.tool()
def check_inventory(product_id: str, quantity: int) -> dict:
    """Check whether the store has at least `quantity` units of a product in stock """
    product_id = product_id.strip()

    if quantity < 1:
        return {"error": f"Product quantity must be at least 1, got {quantity}"}

    with connect() as conn:
        row = conn.execute(
            """ SELECT product_id, stock FROM inventory WHERE product_id = ?
            """,
            (product_id,),
        ).fetchone()

    if row is None:
        return {"error": f"Product {product_id} not found"}

    return{
            "product_id": row["product_id"],
            "requested": quantity,
            "in_stock": row["stock"],
            "available": row["stock"] >= quantity,
             
        }

@mcp.tool()
def get_shipping_quote(items: list[dict], destination: str = "DE") -> dict:
    """Quote shipping cost and delivery date for a whole order.
    items: list of {"product_id": str, "quantity": int}
    destination: shipping zone code, e.g. "DE"
    """

    destination = destination.strip().upper()
    if not items:
        return {"error":"Order must contain at least one item"}

    with connect() as conn:
        rate = conn.execute(
            """select * from shipping_rates WHERE zone = ?
            """,
            (destination,),

        ).fetchone()

    if rate is None:
        return {"error": f"Store does not ship to {destination}"}

    item_count = 0
    subtotal_cents = 0

    with connect() as conn:
        for item in items:
            product_id = item["product_id"].strip()
            quantity = item["quantity"]
            if quantity < 1:
                return {"error": f"Quantity for {product_id} must be at least 1, got {quantity}"}

            row = conn.execute(
                "select price_cents from inventory WHERE product_id =?",
                (product_id,),
            ).fetchone()

            if row is None:
                return {"error": f"Product not found {product_id}"}

            item_count += quantity
            subtotal_cents += row["price_cents"] * quantity

    threshold = rate["free_threshold_cents"]
    if threshold is not None and subtotal_cents >= threshold:
        shipping_cents = 0
    else: 
        shipping_cents = rate["base_cents"] + rate["per_extra_item_cents"] * (item_count -1)

    delivery_date = date.today() + timedelta(days=rate["delivery_days"])

    return {
        "destination": destination,
        "item_count": item_count,
        "subtotal": cents_to_price(subtotal_cents),
        "shipping": cents_to_price(shipping_cents),
        "currency": "EUR",
        "delivery_days": rate["delivery_days"],
        "delivery_date": delivery_date.isoformat(),
    }

@mcp.tool()
def create_cart(items: list[dict]) -> dict:
    """Create a cart from a list of {"product_id": str, "quantity": int}.
    Checks stock and saves the current prices. Returns the cart_id needed for checkout."""
    # PART A: guard, empty order → error
    if not items:
        return {"error":"Order must contain at least one item"}

    lines = []
    subtotal_cents = 0

    with connect() as conn:
        for item in items:
            product_id = item["product_id"].strip()
            quantity = item["quantity"]
            if quantity < 1:
                return {"error": f"Quantity for {product_id} must be at least 1, got {quantity}"}

            row = conn.execute(
                "select price_cents, stock from inventory WHERE product_id =?",
                (product_id,),
            ).fetchone()

            if row is None:
                return {"error": f"Product not found {product_id}"}

            if row["stock"] < quantity:
                return {"error": f"Only {row['stock']} of {product_id} in stock, requested {quantity}"}

            lines.append(
                {
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_price_cents": row["price_cents"],
                }
            )
            subtotal_cents += row["price_cents"] * quantity

        quote = get_shipping_quote(items)                 # same shipping the user was shown
        if "error" in quote:
            return quote
        shipping_cents = to_cents(Decimal(quote["shipping"]))

        cart_id = uuid4().hex
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        conn.execute(
            "INSERT INTO carts (cart_id, items, shipping_cents, created_at) VALUES (?, ?, ?, ?)",
            (cart_id, json.dumps(lines), shipping_cents, created_at),
        )

    return {
        "cart_id": cart_id,
        "lines": lines,
        "subtotal": cents_to_price(subtotal_cents),
        "shipping": cents_to_price(shipping_cents),
        "total": cents_to_price(subtotal_cents + shipping_cents),
        "currency": "EUR",
    }

@mcp.tool()
def checkout(cart_id: str, approval_token: str, expected_total: str,
             payment_method: str = "pm_card_visa") -> dict:
    """Authorize payment for a cart with Stripe test mode: the money is reserved, not yet taken.
    Needs the approval token and the total the user approved; a cart can only be checked out once."""
    cart_id = cart_id.strip()
    if not approval_token.strip():
        return {"error": "Checkout requires an approval token"}

    # PART A: read the cart and check it (no payment yet)
    with connect() as conn:
        cart = conn.execute(
            "SELECT items, shipping_cents FROM carts WHERE cart_id = ?", (cart_id,)
        ).fetchone()
        if cart is None:
            return {"error": f"Cart {cart_id} not found"}
        existing = conn.execute(
            "SELECT order_id FROM orders WHERE cart_id = ?", (cart_id,)
        ).fetchone()
        if existing is not None:
            return {"error": f"Cart {cart_id} was already checked out as order {existing['order_id']}"}

    lines = json.loads(cart["items"])
    total_cents = sum(line["unit_price_cents"] * line["quantity"] for line in lines) + cart["shipping_cents"]
    if total_cents != to_cents(Decimal(expected_total)):
        return {"error": f"Cart total {cents_to_price(total_cents)} EUR differs from the approved {expected_total} EUR"}
    problem = approval_token_problem(approval_token, STORE_KEY,          # M6: only a signed approval for
                                     [(line["product_id"], line["quantity"]) for line in lines],   # exactly
                                     total_cents)                         # this cart and total may pay
    if problem:
        return {"error": problem}

    # PART B: reserve the money with Stripe (capture comes later, D15)
    try:
        intent = stripe.PaymentIntent.create(
            api_key=stripe_key(),
            amount=total_cents,
            currency="eur",
            payment_method=payment_method,
            automatic_payment_methods={"enabled": True, "allow_redirects": "never"},   # no bank redirects in a CLI
            capture_method="manual",
            confirm=True,
            idempotency_key=f"authorize-{cart_id}-{approval_token}",
            metadata={"store": STORE_KEY, "cart_id": cart_id},
        )
    except stripe.CardError as error:
        return {"error": f"Payment declined: {error.user_message}"}
    except (stripe.StripeError, RuntimeError) as error:
        return {"error": f"Payment failed: {error}"}
    if intent.status == "requires_action":                 # the bank wants 3-D Secure: not supported here
        try:
            stripe.PaymentIntent.cancel(intent.id, api_key=stripe_key())   # don't leave it half-open
        except stripe.StripeError:
            pass                                           # it expires by itself; nothing was reserved
        return {"error": "This card needs extra authentication (3-D Secure), which this demo "
                         "doesn't support. Nothing was charged."}
    if intent.status != "requires_capture":
        return {"error": f"Payment not authorized (status {intent.status})"}

    # PART C: record the order as authorized
    order_id = uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect() as conn:
        conn.execute(
            "INSERT INTO orders (order_id, cart_id, total_cents, status, payment_intent_id, approval_token, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (order_id, cart_id, total_cents, "authorized", intent.id, approval_token, created_at),
        )

    return {"order_id": order_id, "cart_id": cart_id, "status": "authorized",
            "total": cents_to_price(total_cents), "currency": "EUR", "payment_intent_id": intent.id}


def get_order(order_id: str):
    """One order row, or None."""
    with connect() as conn:
        return conn.execute("SELECT * FROM orders WHERE order_id = ?", (order_id.strip(),)).fetchone()

def set_order_status(order_id: str, status: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE orders SET status = ? WHERE order_id = ?", (status, order_id))

def order_result(order, status: str) -> dict:
    return {"order_id": order["order_id"], "status": status, "total": cents_to_price(order["total_cents"]),
            "currency": "EUR", "payment_intent_id": order["payment_intent_id"]}


@mcp.tool()
def capture_payment(order_id: str) -> dict:
    """Take the reserved money for an authorized order (D15). Safe to call again: a paid order stays paid."""
    order = get_order(order_id)
    if order is None:
        return {"error": f"Order {order_id} not found"}
    if order["status"] == "paid":
        return order_result(order, "paid")                          # already done: nothing to repeat
    if order["status"] != "authorized":
        return {"error": f"Order {order_id} is {order['status']} and cannot be captured"}
    try:
        stripe.PaymentIntent.capture(order["payment_intent_id"], api_key=stripe_key(),
                                     idempotency_key=f"capture-{order['order_id']}")
    except (stripe.StripeError, RuntimeError) as error:
        return {"error": f"Capture failed: {error}"}
    set_order_status(order["order_id"], "paid")
    return order_result(order, "paid")


@mcp.tool()
def cancel_payment(order_id: str) -> dict:
    """Release the reserved money for an authorized order (D15). Safe to call again: a cancelled order stays cancelled."""
    order = get_order(order_id)
    if order is None:
        return {"error": f"Order {order_id} not found"}
    if order["status"] == "cancelled":
        return order_result(order, "cancelled")
    if order["status"] != "authorized":
        return {"error": f"Order {order_id} is {order['status']}; a paid order needs a refund, not a cancel"}
    try:
        stripe.PaymentIntent.cancel(order["payment_intent_id"], api_key=stripe_key(),
                                    idempotency_key=f"cancel-{order['order_id']}")
    except (stripe.StripeError, RuntimeError) as error:
        return {"error": f"Cancel failed: {error}"}
    set_order_status(order["order_id"], "cancelled")
    return order_result(order, "cancelled")


def cancel_stale_orders(now: datetime | None = None) -> list[str]:
    """Release reservations nobody finished (M6): orders still 'authorized' after STALE_AFTER are cancelled.
    This happens when a browser tab is closed while "Buy the rest anyway?" waits. Returns the cancelled ids."""
    cutoff = ((now or datetime.now(timezone.utc)) - STALE_AFTER).isoformat(timespec="seconds")
    with connect() as conn:
        stale = [row["order_id"] for row in conn.execute(
            "SELECT order_id FROM orders WHERE status = 'authorized' AND created_at < ?", (cutoff,))]
    cancelled = []
    for order_id in stale:
        reply = cancel_payment(order_id)                       # retry-safe; Stripe releases the card hold
        if reply.get("status") == "cancelled":
            cancelled.append(order_id)
        else:
            logger.warning("could not cancel stale order %s: %s", order_id, reply.get("error"))
    return cancelled


if __name__ == "__main__":
    try:
        cancel_stale_orders()              # every start of a store cleans up its own abandoned reservations
    except sqlite3.Error as error:         # a broken database must not stop the store from answering
        logger.warning("stale order cleanup skipped: %s", error)
    mcp.run()
