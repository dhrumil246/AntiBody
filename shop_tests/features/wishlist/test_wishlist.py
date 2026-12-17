def _product_id(client, name):
    return next(p["id"] for p in client.get("/products").json() if p["name"] == name)


def test_wishlist_add_and_no_duplicates(client):
    lamp = _product_id(client, "Desk Lamp")
    mug = _product_id(client, "Ceramic Mug")
    assert client.post("/wishlist/alice", json={"product_id": lamp}).status_code == 200
    client.post("/wishlist/alice", json={"product_id": lamp})
    client.post("/wishlist/alice", json={"product_id": mug})
    ids = client.get("/wishlist/alice").json()
    assert ids == [lamp, mug]


def test_wishlist_unknown_product_404(client):
    assert client.post("/wishlist/bob", json={"product_id": 9999}).status_code == 404
