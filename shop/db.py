import sqlite3

PRODUCTS = [
    ("Desk Lamp", 1999),
    ("Floor Lamp", 4999),
    ("Lamp Shade", 199),
    ("Ceramic Mug", 1299),
    ("French Press", 2899),
    ("Coffee Grinder", 5999),
    ("Notebook", 1000),
    ("Fountain Pen", 8999),
    ("Backpack", 8999),
    ("Bluetooth Speaker", 12999),
    ("Mechanical Keyboard", 24999),
    ("Monitor Stand", 7499),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    price_cents INTEGER NOT NULL,
    stock INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS carts (
    id INTEGER PRIMARY KEY AUTOINCREMENT
);
CREATE TABLE IF NOT EXISTS cart_items (
    cart_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    qty INTEGER NOT NULL,
    PRIMARY KEY (cart_id, product_id)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    total_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS order_items (
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    qty INTEGER NOT NULL,
    unit_cents INTEGER NOT NULL
);
"""


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def init(path: str) -> None:
    conn = connect(path)
    conn.executescript(SCHEMA)
    if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO products (name, price_cents, stock) VALUES (?, ?, 50)",
            PRODUCTS,
        )
    conn.commit()
    conn.close()
