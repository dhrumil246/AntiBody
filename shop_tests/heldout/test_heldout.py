from shop import pricing


def _product_id(client, name):
    return next(p["id"] for p in client.get("/products").json() if p["name"] == name)


def test_discount_boundary(client):
    notebook = _product_id(client, "Notebook")  # 1000
    cart_id = client.post("/cart").json()["cart_id"]
    client.post(f"/cart/{cart_id}/items", json={"product_id": notebook, "qty": 10})
    assert client.get(f"/cart/{cart_id}").json()["discount_cents"] == 1000

    assert pricing.discount(9999) == 0
    assert pricing.discount(10000) == 1000


def test_tax_half_up():
    # 8% of whole cents lands on multiples of 0.04, so an exact .5 fraction cannot occur;
    # check the rounding threshold on both sides instead (54.48 -> 54, 54.56 -> 55).
    assert pricing.tax(681) == 54
    assert pricing.tax(682) == 55


def test_qty_equal_stock_allowed(client):
    lamp = _product_id(client, "Desk Lamp")
    stock = next(p["stock"] for p in client.get("/products").json() if p["id"] == lamp)
    cart_id = client.post("/cart").json()["cart_id"]
    r = client.post(f"/cart/{cart_id}/items", json={"product_id": lamp, "qty": stock})
    assert r.status_code == 200


def test_search_case_insensitive(client):
    upper = client.get("/search", params={"q": "LAMP"}).json()
    lower = client.get("/search", params={"q": "lamp"}).json()
    assert upper == lower
    assert len(upper) >= 3


def test_order_matches_cart_total(client):
    lamp = _product_id(client, "Desk Lamp")
    cart_id = client.post("/cart").json()["cart_id"]
    client.post(f"/cart/{cart_id}/items", json={"product_id": lamp, "qty": 6})
    cart_total = client.get(f"/cart/{cart_id}").json()["total_cents"]
    order = client.post(f"/cart/{cart_id}/checkout").json()
    assert order["total_cents"] == cart_total
    fetched = client.get(f"/orders/{order['order_id']}").json()
    assert fetched["total_cents"] == cart_total
    assert fetched["items"]


def test_unknown_product_404(client):
    cart_id = client.post("/cart").json()["cart_id"]
    r = client.post(f"/cart/{cart_id}/items", json={"product_id": 9999, "qty": 1})
    assert r.status_code == 404
