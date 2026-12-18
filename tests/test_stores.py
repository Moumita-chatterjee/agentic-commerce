from stores.server import get_product_details, search_products
from decimal import Decimal
from stores import server
import pytest
from stores.catalog_data import STORES
from tests.helpers import store_cart_token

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


@pytest.mark.parametrize("store, expected_shipping, expected_days", [
    ("a", "4.50", 6),
    ("b", "7.90", 1),
    ("c", "5.90", 3),
])
def test_shipping_quote_one_item(monkeypatch, store, expected_shipping, expected_days):
    monkeypatch.setattr(server, "DB_PATH", server.STORES_DIR / f"store_{store}.db")
    items = [{"product_id": f"{store.upper()}-101", "quantity": 1}]
    result = server.get_shipping_quote(items)
    assert result["shipping"] == expected_shipping
    assert result["delivery_days"] == expected_days

def test_shipping_free_above_threshold_store_c(monkeypatch):
    monkeypatch.setattr(server, "DB_PATH", server.STORES_DIR / "store_c.db")
    items = [{"product_id": "C-101", "quantity": 4}]
    result = server.get_shipping_quote(items)
    assert result["shipping"] == "0.00"

def test_shipping_rejects_empty_order():
    items = []
    result = server.get_shipping_quote(items)
    assert "error" in result

def test_shipping_rejects_unknown_destination():
    items = [{"product_id": "A-101", "quantity": 1}]
    result = server.get_shipping_quote(items,destination= "US")
    assert "error" in result


@pytest.fixture(params=list(STORES))
def store_copy(request, monkeypatch, store_dbs):
    store = request.param                               # "a", "b" or "c"
    monkeypatch.setattr(server, "DB_PATH", store_dbs / f"store_{store}.db")     # a fresh copy (see conftest.py)
    monkeypatch.setattr(server, "STORE_KEY", store)                             # and act as that store (D18)
    return store

def test_create_cart_returns_cart_id(store_copy):
    product_id = f"{store_copy.upper()}-101"
    price = Decimal(server.get_product_details(product_id)["price"])   # this store's price
    items = [{"product_id": product_id, "quantity": 2}]
    result = server.create_cart(items)
    assert "cart_id" in result
    assert Decimal(result["subtotal"]) == price * 2
    assert Decimal(result["total"]) == Decimal(result["subtotal"]) + Decimal(result["shipping"])

def test_create_cart_rejects_too_many(store_copy):
    items = [{"product_id": f"{store_copy.upper()}-101", "quantity": 999}]
    result = server.create_cart(items)
    assert "error" in result


@pytest.mark.stripe
def test_checkout_authorizes_payment(store_copy):
    items = [{"product_id": f"{store_copy.upper()}-101", "quantity": 2}]
    cart = server.create_cart(items)
    result = server.checkout(cart["cart_id"], store_cart_token(store_copy, cart), cart["total"])
    assert result["status"] == "authorized"
    assert result["total"] == cart["total"]                         # shipping included
    assert result["payment_intent_id"].startswith("pi_")

@pytest.mark.stripe
def test_checkout_twice_is_blocked(store_copy):
    items = [{"product_id":  f"{store_copy.upper()}-101", "quantity": 2}]
    cart = server.create_cart(items)
    first = server.checkout(cart["cart_id"], store_cart_token(store_copy, cart), cart["total"])
    second = server.checkout(cart["cart_id"], store_cart_token(store_copy, cart), cart["total"])                  # checkout the SAME cart again
    assert first["status"] == "authorized"
    assert "error" in second

def test_checkout_requires_token(store_copy):
    items = [{"product_id":  f"{store_copy.upper()}-101", "quantity": 2}]
    cart = server.create_cart(items)
    result = server.checkout(cart["cart_id"], "", cart["total"])                            # checkout with an EMPTY token
    assert "error" in result

def test_checkout_refuses_a_different_total(store_copy):
    items = [{"product_id": f"{store_copy.upper()}-101", "quantity": 2}]
    cart = server.create_cart(items)
    result = server.checkout(cart["cart_id"], store_cart_token(store_copy, cart), "0.01")                         # not what the user approved
    assert "differs from the approved" in result["error"]

@pytest.mark.stripe
def test_checkout_declined_card_saves_no_order(store_copy):
    items = [{"product_id": f"{store_copy.upper()}-101", "quantity": 2}]
    cart = server.create_cart(items)
    result = server.checkout(cart["cart_id"], store_cart_token(store_copy, cart), cart["total"], "pm_card_chargeDeclined")
    assert result["error"].startswith("Payment declined")
    with server.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0

@pytest.mark.stripe
def test_checkout_3d_secure_card_is_refused_clearly(store_copy):
    """Stripe's test card 4000 0025 0000 3155 always asks for 3-D Secure, which the demo doesn't support."""
    cart = server.create_cart([{"product_id": f"{store_copy.upper()}-101", "quantity": 1}])
    result = server.checkout(cart["cart_id"], store_cart_token(store_copy, cart), cart["total"], "pm_card_authenticationRequired")
    assert "3-D Secure" in result["error"]
    assert "Nothing was charged" in result["error"]
    with server.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0


def authorized_order(store):
    """Create a store cart and authorize it with Stripe; return the checkout result."""
    cart = server.create_cart([{"product_id": f"{store.upper()}-101", "quantity": 1}])
    return server.checkout(cart["cart_id"], store_cart_token(store, cart), cart["total"])

@pytest.mark.stripe
def test_capture_marks_order_paid(store_copy):
    order = authorized_order(store_copy)
    result = server.capture_payment(order["order_id"])
    assert result["status"] == "paid"
    assert server.get_order(order["order_id"])["status"] == "paid"

@pytest.mark.stripe
def test_capture_twice_stays_paid(store_copy):
    order = authorized_order(store_copy)
    server.capture_payment(order["order_id"])
    second = server.capture_payment(order["order_id"])                   # e.g. a retry after a lost answer
    assert second["status"] == "paid"

@pytest.mark.stripe
def test_cancel_marks_order_cancelled(store_copy):
    order = authorized_order(store_copy)
    result = server.cancel_payment(order["order_id"])
    assert result["status"] == "cancelled"
    assert server.get_order(order["order_id"])["status"] == "cancelled"

@pytest.mark.stripe
def test_cancel_after_paid_is_refused(store_copy):
    order = authorized_order(store_copy)
    server.capture_payment(order["order_id"])
    result = server.cancel_payment(order["order_id"])
    assert "needs a refund" in result["error"]

@pytest.mark.stripe
def test_capture_after_cancel_is_refused(store_copy):
    order = authorized_order(store_copy)
    server.cancel_payment(order["order_id"])
    result = server.capture_payment(order["order_id"])
    assert "cannot be captured" in result["error"]

def test_unknown_order_is_refused(store_copy):
    assert "not found" in server.capture_payment("no-such-order")["error"]
    assert "not found" in server.cancel_payment("no-such-order")["error"]


def test_stripe_key_accepts_test_key(monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_abc")
    assert server.stripe_key() == "sk_test_abc"


@pytest.mark.parametrize("key", ["", "sk_live_abc", "rk_test_abc"])
def test_stripe_key_refuses_anything_else(monkeypatch, key):
    monkeypatch.setenv("STRIPE_SECRET_KEY", key)
    with pytest.raises(RuntimeError):
        server.stripe_key()
