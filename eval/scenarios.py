"""Load the M8 scenarios and prepare store databases for them."""

import json
import sqlite3
from pathlib import Path

SCENARIO_DIR = Path(__file__).parent.parent / "tests" / "scenarios"


def load_scenarios() -> list[dict]:
    return [json.loads(path.read_text()) for path in sorted(SCENARIO_DIR.glob("*.json"))]


def apply_setup(db_dir: Path, setup: list[dict]) -> None:
    """Change store data before a scenario runs, e.g. {"store": "a", "product_id": "A-102", "stock": 0}."""
    for change in setup:
        with sqlite3.connect(Path(db_dir) / f"store_{change['store']}.db") as conn:
            if "stock" in change:
                conn.execute("UPDATE inventory SET stock = ? WHERE product_id = ?", (change["stock"], change["product_id"]))
            if "price_cents" in change:
                conn.execute("UPDATE inventory SET price_cents = ? WHERE product_id = ?",
                             (change["price_cents"], change["product_id"]))
