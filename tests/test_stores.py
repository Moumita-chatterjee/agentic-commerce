from stores.server import get_product_details, search_products
from decimal import Decimal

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