"""Fixtures shared by all test files (pytest loads this file automatically)."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from stores.catalog_data import STORES

STORES_DIR = Path(__file__).parent.parent / "stores"


@pytest.fixture(autouse=True)
def approval_secret(monkeypatch):
    """Every test signs and checks approval tokens with the same known secret (D18)."""
    monkeypatch.setenv("APPROVAL_SECRET", "test-approval-secret-0123456789abcdef")


@pytest.fixture
def store_dbs(tmp_path):
    """Temporary copies of the three store databases, with no carts or orders yet:
    tests write here, never to the real ones, and start like a fresh store."""
    for store in STORES:
        copy = tmp_path / f"store_{store}.db"
        shutil.copy(STORES_DIR / f"store_{store}.db", copy)
        with sqlite3.connect(copy) as conn:
            conn.execute("DELETE FROM orders")              # orders first: they refer to carts
            conn.execute("DELETE FROM carts")
    return tmp_path
