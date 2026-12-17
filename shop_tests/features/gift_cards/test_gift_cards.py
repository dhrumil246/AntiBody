def _product_id(client, name):
    return next(p["id"] for p in client.get("/products").json() if p["name"] == name)


def test_gift_card_reduces_taxable_amount(client):
    cart_id = client.post("/cart").json()["cart_id"]
    client.post(f"/cart/{cart_id}/items", json={"product_id": _product_id(client, "Desk Lamp"), "qty": 2})
    client.post(f"/cart/{cart_id}/items", json={"product_id": _product_id(client, "Mechanical Keyboard"), "qty": 1})
    r = client.post(f"/cart/{cart_id}/gift-card", json={"code": "GIFT10"})
    assert r.status_code == 200
    view = client.get(f"/cart/{cart_id}").json()
    assert view["tax_cents"] == 2008
    assert view["total_cents"] == 27106


def test_gift_card_total_never_below_zero(client):
    cart_id = client.post("/cart").json()["cart_id"]
    client.post(f"/cart/{cart_id}/items", json={"product_id": _product_id(client, "Lamp Shade"), "qty": 1})
    r = client.post(f"/cart/{cart_id}/gift-card", json={"code": "GIFT50"})
    assert r.status_code == 200
    assert client.get(f"/cart/{cart_id}").json()["total_cents"] == 0


def test_unknown_gift_code_404(client):
    cart_id = client.post("/cart").json()["cart_id"]
    r = client.post(f"/cart/{cart_id}/gift-card", json={"code": "NOPE"})
    assert r.status_code == 404
