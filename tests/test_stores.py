from stores.server import get_product_details, search_products
from decimal import Decimal
from stores import server
import pytest
from stores.catalog_data import STORES

def test_product_details_found():
    result = get_product_details("A-101")
    assert result["name"] == "Wireless Mouse M185"

def test_product_details_not_found():
    result = get_product_details("Nope")
    assert "error" in result

def test_search_finds_mouse():
    result = search_products("mouse")
    assert len(result) == 3

def test_search_max_price():
    result = search_products("usb", max_price=Decimal("8"))
    assert len(result) == 3

@pytest.mark.parametrize("store",STORES)
def test_store_details_every_store(monkeypatch, store):
    monkeypatch.setattr(server, "DB_PATH", server.STORES_DIR/f"store_{store}.db")
    product_id = f"{store.upper()}-101"
    result = server.get_product_details(product_id)
    assert result["name"] == "Wireless Mouse M185"

@pytest.mark.parametrize("store", STORES)
def test_check_inventory_available_every_store(monkeypatch, store):
    monkeypatch.setattr(server, "DB_PATH", server.STORES_DIR / f"store_{store}.db")
    result = server.check_inventory(f"{store.upper()}-101", 1)
    assert result["available"] is True

def test_check_inventory_out_of_stock(monkeypatch):
    monkeypatch.setattr(server, "DB_PATH", server.STORES_DIR / "store_c.db")
    result = server.check_inventory("C-104", 1)
    assert result["available"] is False

def test_check_inventory_rejects_zero_quantity():
    result = server.check_inventory("A-101", 0)
    assert "error" in result

def test_check_inventory_unknown_product(): 
    result = server.check_inventory("Nope", 1)
    assert "error" in result  
   
@pytest.mark.parametrize("store", STORES)
def test_search_names_match_every_store(monkeypatch, store):
    monkeypatch.setattr(server, "DB_PATH", server.STORES_DIR / f"store_{store}.db")
    result = server.search_products("mouse")
    assert len(result) > 0          # found at least one
    for product in result:
        assert "mouse" in product["name"].lower() 

@pytest.mark.parametrize("store", STORES)
def test_search_max_price_every_store(monkeypatch, store):
    monkeypatch.setattr(server, "DB_PATH", server.STORES_DIR / f"store_{store}.db")
    result = server.search_products("usb", max_price=Decimal("10"))
    assert len(result) > 0
    for product in result:
        assert Decimal(product["price"]) <= Decimal("10.00")       # check this product's price is at most 10

def test_shipping_quote_one_item(monkeypatch, store, expected_shipping, expected_days):
    monkeypatch.setattr(server, "DB_PATH", server.STORES_DIR / f"store_{store}.db")
    items = [{"product_id": f"{store.upper()}-101", "quantity": 1}]
    result = server.get_shipping_quote(items)
    assert result["shipping"] == expected_shipping
    assert result["delivery_days"] == expected_days
