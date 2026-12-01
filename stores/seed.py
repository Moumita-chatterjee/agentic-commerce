"""Create and fill the three store databases from catalog_data.py.

Run from the project root:  python -m stores.seed
"""

import json
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from stores.catalog_data import SHARED_PRODUCTS, STORE_ONLY_PRODUCTS, STORES

STORES_DIR = Path(__file__).parent
SCHEMA = (STORES_DIR / "schema.sql").read_text()

def to_cents(amount: Decimal) -> int:
    """Convert euros to whole cents, e.g. Decimal('13.50') -> 1350"""
    return int((amount * 100).quantize(Decimal("1")))

def insert_product(conn, product_id, product, price_cents, stock, now):
    """Insert one product and its inventory row."""
    conn.execute(
        "INSERT INTO products VALUES (?, ?, ?, ?, ?, ?)",
        (product_id, product["name"], product["category"], product["brand"],
        product["description"], json.dumps(product["attributes"]))
    )
    conn.execute(
        "INSERT INTO inventory VALUES (?, ?, ?, ?)",
        (product_id, price_cents, stock, now),
    )

def build_store(key: str) -> None:
    config = STORES[key]
    db_path = STORES_DIR / f"store_{key}.db"
    db_path.unlink(missing_ok=True)

    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # 1. Shared products: base price adjusted by the store's multiplier
    for number, product in enumerate(SHARED_PRODUCTS, start=101):
        product_id = f"{config['prefix']}-{number}"
        price = Decimal(product["base_price"]) * Decimal(config["price_multiplier"])
        stock = config["stock_overrides"].get(product["sku"], config["default_stock"])
        insert_product(conn, product_id, product, to_cents(price), stock, now)

    # 2. Store-only products: YOUR TURN (write the loop here)
    for number,product in enumerate(STORE_ONLY_PRODUCTS[key],start=201):
        product_id = f"{config['prefix']}-{number}"
        price_cents = to_cents( Decimal(product["price"]))
        insert_product(conn, product_id, product, price_cents, product["stock"], now)

    # 3. Shipping rates
    s = config["shipping"]
    conn.execute(
        "INSERT INTO shipping_rates VALUES (?, ?, ?, ?, ?)",
        (s["zone"], s["base_cents"], s["per_extra_item_cents"],
         s["free_threshold_cents"], s["delivery_days"]),
    )

    conn.commit()
    conn.close()

if __name__ == "__main__":
    for key in STORES:
        build_store(key)
        print(f"Built store_{key}.db")