import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from shop import db, pricing

DEFAULT_DB = "runs/tmp/shop.db"


def db_path() -> str:
    path = os.environ.get("SHOP_DB", DEFAULT_DB)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return path


db.init(db_path())

app = FastAPI(title="Shop")


class CartItemIn(BaseModel):
    product_id: int
    qty: int


def cart_view(conn, cart_id: int) -> dict:
    rows = conn.execute(
        "SELECT ci.product_id, ci.qty, p.price_cents FROM cart_items ci "
        "JOIN products p ON p.id = ci.product_id WHERE ci.cart_id = ? ORDER BY ci.product_id",
        (cart_id,),
    ).fetchall()
    items = []
    lines = []
    for r in rows:
        line = pricing.line_cents(r["price_cents"], r["qty"])
        items.append({
            "product_id": r["product_id"],
            "qty": r["qty"],
            "unit_cents": r["price_cents"],
            "line_cents": line,
        })
        lines.append((r["price_cents"], r["qty"]))
    sub = pricing.subtotal(lines)
    disc = pricing.discount(sub)
    # @anchor:cart_total
    tax_cents = pricing.tax(sub - disc)
    tot = pricing.total(sub, disc, tax_cents)
    return {
        "items": items,
        "subtotal_cents": sub,
        "discount_cents": disc,
        "tax_cents": tax_cents,
        "total_cents": tot,
    }


def _cart_or_404(conn, cart_id: int):
    if conn.execute("SELECT 1 FROM carts WHERE id = ?", (cart_id,)).fetchone() is None:
        raise HTTPException(status_code=404, detail="cart not found")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/products")
def products():
    conn = db.connect(db_path())
    rows = conn.execute("SELECT id, name, price_cents, stock FROM products ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/search")
def search(q: str = ""):
    conn = db.connect(db_path())
    rows = conn.execute("SELECT id, name, price_cents, stock FROM products").fetchall()
    conn.close()
    needle = q.lower()
    found = [dict(r) for r in rows if needle in r["name"].lower()]
    found.sort(key=lambda p: p["price_cents"])
    return found


@app.post("/cart")
def create_cart():
    conn = db.connect(db_path())
    cur = conn.execute("INSERT INTO carts DEFAULT VALUES")
    conn.commit()
    cart_id = cur.lastrowid
    conn.close()
    return {"cart_id": cart_id}


@app.post("/cart/{cart_id}/items")
def add_item(cart_id: int, item: CartItemIn):
    conn = db.connect(db_path())
    _cart_or_404(conn, cart_id)
    prod = conn.execute(
        "SELECT id, price_cents, stock FROM products WHERE id = ?", (item.product_id,)
    ).fetchone()
    if prod is None:
        conn.close()
        raise HTTPException(status_code=404, detail="product not found")
    existing = conn.execute(
        "SELECT qty FROM cart_items WHERE cart_id = ? AND product_id = ?",
        (cart_id, item.product_id),
    ).fetchone()
    new_qty = item.qty if existing is None else existing["qty"] + item.qty
    if item.qty < 1 or new_qty > prod["stock"]:
        conn.close()
        raise HTTPException(status_code=400, detail="invalid qty")
    if existing is None:
        conn.execute(
            "INSERT INTO cart_items (cart_id, product_id, qty) VALUES (?, ?, ?)",
            (cart_id, item.product_id, item.qty),
        )
    else:
        conn.execute(
            "UPDATE cart_items SET qty = qty + ? WHERE cart_id = ? AND product_id = ?",
            (item.qty, cart_id, item.product_id),
        )
    conn.commit()
    view = cart_view(conn, cart_id)
    conn.close()
    return view


@app.get("/cart/{cart_id}")
def get_cart(cart_id: int):
    conn = db.connect(db_path())
    _cart_or_404(conn, cart_id)
    view = cart_view(conn, cart_id)
    conn.close()
    return view


@app.post("/cart/{cart_id}/checkout")
def checkout(cart_id: int):
    conn = db.connect(db_path())
    _cart_or_404(conn, cart_id)
    conn.isolation_level = None
    conn.execute("BEGIN IMMEDIATE")
    view = cart_view(conn, cart_id)
    if not view["items"]:
        conn.execute("ROLLBACK")
        conn.close()
        raise HTTPException(status_code=409, detail="cart is empty")
    for it in view["items"]:
        cur = conn.execute(
            "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
            (it["qty"], it["product_id"], it["qty"]),
        )
        if cur.rowcount == 0:
            conn.execute("ROLLBACK")
            conn.close()
            raise HTTPException(status_code=409, detail="insufficient stock")
    cur = conn.execute(
        "INSERT INTO orders (total_cents) VALUES (?)", (view["total_cents"],)
    )
    order_id = cur.lastrowid
    for it in view["items"]:
        conn.execute(
            "INSERT INTO order_items (order_id, product_id, qty, unit_cents) VALUES (?, ?, ?, ?)",
            (order_id, it["product_id"], it["qty"], it["unit_cents"]),
        )
    conn.execute("DELETE FROM cart_items WHERE cart_id = ?", (cart_id,))
    conn.execute("COMMIT")
    conn.close()
    return {"order_id": order_id, "total_cents": view["total_cents"]}


@app.get("/orders/{order_id}")
def get_order(order_id: int):
    conn = db.connect(db_path())
    row = conn.execute("SELECT id, total_cents FROM orders WHERE id = ?", (order_id,)).fetchone()
    if row is None:
        conn.close()
        raise HTTPException(status_code=404, detail="order not found")
    items = conn.execute(
        "SELECT product_id, qty, unit_cents FROM order_items WHERE order_id = ?", (order_id,)
    ).fetchall()
    conn.close()
    return {
        "order_id": row["id"],
        "total_cents": row["total_cents"],
        "items": [dict(i) for i in items],
    }
# @anchor:routes
