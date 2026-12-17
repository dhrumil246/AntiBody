def _product_id(client, name):
    return next(p["id"] for p in client.get("/products").json() if p["name"] == name)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_search_sorted_and_filtered(client):
    r = client.get("/search", params={"q": "lamp"})
    assert r.status_code == 200
    items = r.json()
    assert items
    assert all("lamp" in p["name"].lower() for p in items)
    prices = [p["price_cents"] for p in items]
    assert prices == sorted(prices)


def test_cart_totals(client):
    lamp = _product_id(client, "Desk Lamp")        # 1999
    kb = _product_id(client, "Mechanical Keyboard")  # 24999
    cart_id = client.post("/cart").json()["cart_id"]
    client.post(f"/cart/{cart_id}/items", json={"product_id": lamp, "qty": 2})
    r = client.post(f"/cart/{cart_id}/items", json={"product_id": kb, "qty": 1})
    assert r.status_code == 200
    view = client.get(f"/cart/{cart_id}").json()
    assert view["subtotal_cents"] == 28997
    assert view["discount_cents"] == 2899
    assert view["tax_cents"] == 2088
    assert view["total_cents"] == 28186


def test_qty_zero_rejected(client):
    lamp = _product_id(client, "Desk Lamp")
    cart_id = client.post("/cart").json()["cart_id"]
    r = client.post(f"/cart/{cart_id}/items", json={"product_id": lamp, "qty": 0})
    assert r.status_code == 400


def test_checkout_decrements_stock(client):
    lamp = _product_id(client, "Desk Lamp")
    cart_id = client.post("/cart").json()["cart_id"]
    client.post(f"/cart/{cart_id}/items", json={"product_id": lamp, "qty": 3})
    r = client.post(f"/cart/{cart_id}/checkout")
    assert r.status_code == 200
    assert "order_id" in r.json()
    stock = next(p["stock"] for p in client.get("/products").json() if p["id"] == lamp)
    assert stock == 47


def test_checkout_empty_409(client):
    cart_id = client.post("/cart").json()["cart_id"]
    r = client.post(f"/cart/{cart_id}/checkout")
    assert r.status_code == 409
