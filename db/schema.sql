CREATE TABLE users (
    user_id    TEXT PRIMARY KEY,
    first_name TEXT NOT NULL,
    last_name  TEXT NOT NULL,
    email      TEXT NOT NULL UNIQUE,
    address1   TEXT,
    address2   TEXT,
    city       TEXT,
    state      TEXT,
    country    TEXT,
    zip        TEXT
);

CREATE TABLE payment_methods (
    payment_method_id TEXT PRIMARY KEY,
    user_id   TEXT NOT NULL REFERENCES users(user_id),
    source    TEXT NOT NULL,
    brand     TEXT,
    last_four TEXT
);

CREATE TABLE products (
    product_id TEXT PRIMARY KEY,
    name       TEXT NOT NULL
);

CREATE TABLE variants (
    item_id    TEXT PRIMARY KEY,
    product_id TEXT NOT NULL REFERENCES products(product_id),
    price      NUMERIC(10,2) NOT NULL CHECK (price >= 0),
    options    JSONB NOT NULL,
    available  BOOLEAN NOT NULL,

    UNIQUE (item_id, product_id)
);

CREATE TABLE orders (
    order_id TEXT PRIMARY KEY,
    user_id  TEXT NOT NULL REFERENCES users(user_id),
    status   TEXT NOT NULL
        CHECK (status IN ('pending', 'processed', 'delivered', 'cancelled')),
    address1 TEXT,
    address2 TEXT,
    city     TEXT,
    state    TEXT,
    country  TEXT,
    zip      TEXT
);

CREATE TABLE order_items (
    order_item_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id   TEXT NOT NULL REFERENCES orders(order_id),
    item_id    TEXT NOT NULL,
    product_id TEXT NOT NULL,
    name       TEXT NOT NULL,
    price      NUMERIC(10,2) NOT NULL CHECK (price >= 0),
    options    JSONB NOT NULL,

    FOREIGN KEY (item_id, product_id)
        REFERENCES variants(item_id, product_id),

    UNIQUE (order_id, order_item_id)
);

CREATE TABLE fulfillments (
    fulfillment_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id    TEXT NOT NULL REFERENCES orders(order_id),
    tracking_id TEXT NOT NULL,

    UNIQUE (order_id, fulfillment_id)
);

CREATE TABLE fulfillment_items (
    order_id       TEXT NOT NULL,
    fulfillment_id BIGINT NOT NULL,
    order_item_id  BIGINT NOT NULL,

    PRIMARY KEY (fulfillment_id, order_item_id),

    FOREIGN KEY (order_id, fulfillment_id)
        REFERENCES fulfillments(order_id, fulfillment_id),

    FOREIGN KEY (order_id, order_item_id)
        REFERENCES order_items(order_id, order_item_id)
);

CREATE TABLE payments (
    payment_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id   TEXT NOT NULL REFERENCES orders(order_id),
    transaction_type TEXT NOT NULL
        CHECK (transaction_type IN ('payment', 'refund')),
    amount NUMERIC(10,2) NOT NULL CHECK (amount >= 0),
    payment_method_id TEXT NOT NULL
        REFERENCES payment_methods(payment_method_id)
);
