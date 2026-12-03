"""MCP server for one mock store.

Run from the project root:  python -m stores.server a
"""

import json
import sqlite3
import sys
from decimal import Decimal
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from stores.seed import to_cents

STORES_DIR = Path(__file__).parent
STORE_KEY = sys.argv[1] if len(sys.argv) >1 else "a"
DB_PATH = STORES_DIR / f"store_{STORE_KEY}.db"

mcp = MCPServer(f"store_{STORE_KEY}")

def connect() -> sqlite3.Connection:
    """Open the store database; rows behave like dicts (row["name"])"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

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


if __name__ == "__main__":
    mcp.run()

   