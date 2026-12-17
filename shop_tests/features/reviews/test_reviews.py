def _product_id(client, name):
    return next(p["id"] for p in client.get("/products").json() if p["name"] == name)


def test_reviews_count_and_avg(client):
    pid = _product_id(client, "Desk Lamp")
    assert client.post(f"/products/{pid}/reviews", json={"rating": 5}).status_code == 200
    client.post(f"/products/{pid}/reviews", json={"rating": 4})
    body = client.get(f"/products/{pid}/reviews").json()
    assert body == {"count": 2, "avg": 4.5}


def test_review_rating_bounds(client):
    pid = _product_id(client, "Desk Lamp")
    assert client.post(f"/products/{pid}/reviews", json={"rating": 0}).status_code == 400
    assert client.post(f"/products/{pid}/reviews", json={"rating": 6}).status_code == 400


def test_review_unknown_product_404(client):
    assert client.post("/products/9999/reviews", json={"rating": 5}).status_code == 404
