CREATE TABLE products (
    product_id   TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    category     TEXT NOT NULL,
    brand        TEXT NOT NULL,
    description  TEXT NOT NULL,
    attributes   TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE inventory (
    product_id   TEXT PRIMARY KEY REFERENCES products(product_id),
    price_cents  INTEGER NOT NULL CHECK (price_cents > 0),
    stock        INTEGER NOT NULL CHECK (stock >= 0),
    updated_at   TEXT NOT NULL
);

CREATE TABLE shipping_rates(
    zone TEXT PRIMARY KEY,
    base_cents INTEGER NOT NULL CHECK (base_cents >= 0),
    per_extra_item_cents INTEGER NOT NULL  CHECK (per_extra_item_cents >= 0),
    free_threshold_cents INTEGER CHECK (free_threshold_cents > 0),
    delivery_days INTEGER NOT NULL CHECK (delivery_days >= 1)
);

CREATE TABLE carts(
    cart_id TEXT PRIMARY KEY,
    items TEXT NOT NULL,
    shipping_cents INTEGER NOT NULL CHECK (shipping_cents >= 0),
    created_at TEXT NOT NULL
);

CREATE TABLE orders(
    order_id TEXT PRIMARY KEY,
    cart_id TEXT NOT NULL UNIQUE REFERENCES carts(cart_id),
    total_cents INTEGER NOT NULL CHECK (total_cents > 0),
    status TEXT NOT NULL CHECK (status IN ('authorized', 'paid', 'cancelled')),
    payment_intent_id TEXT NOT NULL,
    approval_token TEXT NOT NULL,
    created_at TEXT NOT NULL
);