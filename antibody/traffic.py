"""Traffic journeys plus an independent oracle.

The oracle restates the shop's pricing rules here; it never imports `shop`.
"""
import asyncio
import random
from typing import Callable

import httpx

from antibody.types import Sample

# ---- independent oracle ----------------------------------------------------

def _subtotal(lines: list[tuple[int, int]]) -> int:
    return sum(unit * qty for unit, qty in lines)


def _discount(sub: int) -> int:
    return (sub * 10) // 100 if sub >= 10000 else 0


def _tax(amount: int) -> int:
    return (amount * 8 + 50) // 100


def _total(sub: int, disc: int, tax: int) -> int:
    return sub - disc + tax


GIFT_CODES = {"GIFT10": 1000, "GIFT50": 5000}

# ---- helpers ---------------------------------------------------------------

JOURNEYS: dict[str, Callable] = {}


def journey(fn):
    JOURNEYS[fn.__name__] = fn
    return fn


def _rng_for(seed: int, name: str) -> random.Random:
    r = random.Random(f"{seed}:{name}")
    r.seed_value = seed  # type: ignore[attr-defined]
    return r


async def _call(client: httpx.AsyncClient, method: str, path: str, body: dict | None = None):
    try:
        if body is not None:
            r = await client.request(method, path, json=body)
        else:
            r = await client.request(method, path)
        try:
            data = r.json()
        except ValueError:
            data = None
        return r.status_code, data, r.text[:800]
    except httpx.HTTPError as e:
        return 0, None, f"connection error: {type(e).__name__}"


def _s(name, seed, method, path, body, status, response, invariant, ok, detail) -> Sample:
    return Sample(journey=name, method=method, path=path, body=body, status=status,
                  response=response, invariant=invariant, ok=bool(ok), detail=detail, seed=seed)


async def _products(client) -> list[dict]:
    st, data, _ = await _call(client, "GET", "/products")
    return data if st == 200 and isinstance(data, list) else []


async def _new_cart(client) -> int | None:
    st, data, _ = await _call(client, "POST", "/cart")
    return data["cart_id"] if st == 200 and isinstance(data, dict) and "cart_id" in data else None


async def _cart_view(client, cart_id: int):
    return await _call(client, "GET", f"/cart/{cart_id}")


def _totals_samples(name, seed, path, body, st, view, text, lines) -> list[Sample]:
    sub = _subtotal(lines)
    disc = _discount(sub)
    tax = _tax(sub - disc)
    tot = _total(sub, disc, tax)
    v = view if isinstance(view, dict) else {}
    items = v.get("items", [])
    return [
        _s(name, seed, "GET", path, body, st, text, "line_total",
           st == 200 and len(items) == len(lines)
           and all(it["line_cents"] == it["unit_cents"] * it["qty"] for it in items),
           "line_cents == unit_cents * qty"),
        _s(name, seed, "GET", path, body, st, text, "subtotal",
           st == 200 and v.get("subtotal_cents") == sub, f"expected {sub}"),
        _s(name, seed, "GET", path, body, st, text, "discount",
           st == 200 and v.get("discount_cents") == disc, f"expected {disc}"),
        _s(name, seed, "GET", path, body, st, text, "tax",
           st == 200 and v.get("tax_cents") == tax, f"expected {tax}"),
        _s(name, seed, "GET", path, body, st, text, "total",
           st == 200 and v.get("total_cents") == tot, f"expected {tot}"),
    ]


# ---- journeys --------------------------------------------------------------

@journey
async def browse_search(client, rng, seed):
    out = []
    st, prods, text = await _call(client, "GET", "/products")
    out.append(_s("browse_search", seed, "GET", "/products", None, st, text, "status",
                  st == 200 and isinstance(prods, list) and len(prods) > 0, "products listed"))
    if st != 200 or not isinstance(prods, list) or not prods:
        return out
    words = sorted({w.lower() for p in prods for w in p["name"].split() if len(w) >= 3})
    q = rng.choice(words)
    path = f"/search?q={q}"
    st, data, text = await _call(client, "GET", path)
    out.append(_s("browse_search", seed, "GET", path, None, st, text, "search_filter",
                  st == 200 and isinstance(data, list)
                  and all(q in p["name"].lower() for p in data), f"q={q}"))
    prices = [p["price_cents"] for p in data] if isinstance(data, list) else []
    out.append(_s("browse_search", seed, "GET", path, None, st, text, "search_sorted",
                  st == 200 and prices == sorted(prices), f"q={q}"))
    return out


@journey
async def cart_totals(client, rng, seed):
    prods = await _products(client)
    if not prods:
        return [_s("cart_totals", seed, "GET", "/products", None, 0, "", "status", False, "no products")]
    cart_id = await _new_cart(client)
    if cart_id is None:
        return [_s("cart_totals", seed, "POST", "/cart", None, 0, "", "status", False, "no cart")]
    picked = rng.sample(prods, 2)
    lines = []
    for p in picked:
        qty = rng.randint(1, 2)
        await _call(client, "POST", f"/cart/{cart_id}/items", {"product_id": p["id"], "qty": qty})
        lines.append((p["price_cents"], qty))
    st, view, text = await _cart_view(client, cart_id)
    return _totals_samples("cart_totals", seed, f"/cart/{cart_id}", None, st, view, text, lines)


@journey
async def bulk_discount(client, rng, seed):
    prods = [p for p in await _products(client) if p["price_cents"] >= 1000]
    if not prods:
        return [_s("bulk_discount", seed, "GET", "/products", None, 0, "", "status", False, "no products")]
    cart_id = await _new_cart(client)
    if cart_id is None:
        return [_s("bulk_discount", seed, "POST", "/cart", None, 0, "", "status", False, "no cart")]
    p = rng.choice(prods)
    qty = min(p["stock"], -(-10000 // p["price_cents"]) + rng.randint(0, 1))
    await _call(client, "POST", f"/cart/{cart_id}/items", {"product_id": p["id"], "qty": qty})
    st, view, text = await _cart_view(client, cart_id)
    return _totals_samples("bulk_discount", seed, f"/cart/{cart_id}", None, st, view, text,
                           [(p["price_cents"], qty)])


@journey
async def bad_qty(client, rng, seed):
    prods = await _products(client)
    if not prods:
        return [_s("bad_qty", seed, "GET", "/products", None, 0, "", "status", False, "no products")]
    cart_id = await _new_cart(client)
    if cart_id is None:
        return [_s("bad_qty", seed, "POST", "/cart", None, 0, "", "status", False, "no cart")]
    p = rng.choice(prods)
    out = []
    for qty in (0, p["stock"] + 1):
        body = {"product_id": p["id"], "qty": qty}
        st, _, text = await _call(client, "POST", f"/cart/{cart_id}/items", body)
        out.append(_s("bad_qty", seed, "POST", f"/cart/{cart_id}/items", body, st, text, "status",
                      st == 400, f"qty={qty} must be rejected"))
    return out


@journey
async def checkout(client, rng, seed):
    prods = await _products(client)
    if not prods:
        return [_s("checkout", seed, "GET", "/products", None, 0, "", "status", False, "no products")]
    cart_id = await _new_cart(client)
    if cart_id is None:
        return [_s("checkout", seed, "POST", "/cart", None, 0, "", "status", False, "no cart")]
    p = rng.choice(prods)
    qty = rng.randint(1, 3)
    await _call(client, "POST", f"/cart/{cart_id}/items", {"product_id": p["id"], "qty": qty})
    sub = p["price_cents"] * qty
    disc = _discount(sub)
    expected = _total(sub, disc, _tax(sub - disc))
    st, order, text = await _call(client, "POST", f"/cart/{cart_id}/checkout")
    out = [_s("checkout", seed, "POST", f"/cart/{cart_id}/checkout", None, st, text, "order_total",
              st == 200 and isinstance(order, dict) and order.get("total_cents") == expected,
              f"expected {expected}")]
    after = next((x for x in await _products(client) if x["id"] == p["id"]), None)
    out.append(_s("checkout", seed, "GET", "/products", None, st, text, "stock_decrement",
                  after is not None and after["stock"] == p["stock"] - qty,
                  f"expected stock {p['stock'] - qty}"))
    return out


@journey
async def gift_card(client, rng, seed):
    prods = [p for p in await _products(client) if p["price_cents"] >= 1000]
    if not prods:
        return [_s("gift_card", seed, "GET", "/products", None, 0, "", "status", False, "no products")]
    cart_id = await _new_cart(client)
    if cart_id is None:
        return [_s("gift_card", seed, "POST", "/cart", None, 0, "", "status", False, "no cart")]
    p = rng.choice(prods)
    qty = min(p["stock"], -(-12000 // p["price_cents"]) + rng.randint(0, 1))
    await _call(client, "POST", f"/cart/{cart_id}/items", {"product_id": p["id"], "qty": qty})
    body = {"code": "GIFT10"}
    st, _, text = await _call(client, "POST", f"/cart/{cart_id}/gift-card", body)
    if st == 404:
        return []  # feature not deployed
    if st != 200:
        return [_s("gift_card", seed, "POST", f"/cart/{cart_id}/gift-card", body, st, text, "status",
                   False, "gift card apply failed")]
    sub = p["price_cents"] * qty
    disc = _discount(sub)
    gift = min(GIFT_CODES["GIFT10"], sub - disc)
    tax_exp = _tax(sub - disc - gift)
    tot_exp = max(0, _total(sub, disc, tax_exp) - gift)
    st, view, text = await _cart_view(client, cart_id)
    v = view if isinstance(view, dict) else {}
    out = [
        _s("gift_card", seed, "GET", f"/cart/{cart_id}", None, st, text, "gift_floor",
           st == 200 and v.get("total_cents", -1) >= 0, "total never below 0"),
        _s("gift_card", seed, "GET", f"/cart/{cart_id}", None, st, text, "tax",
           st == 200 and v.get("tax_cents") == tax_exp, f"expected {tax_exp}"),
        _s("gift_card", seed, "GET", f"/cart/{cart_id}", None, st, text, "total",
           st == 200 and v.get("total_cents") == tot_exp, f"expected {tot_exp}"),
    ]
    bad = {"code": "NOPE"}
    st2, _, text2 = await _call(client, "POST", f"/cart/{cart_id}/gift-card", bad)
    out.append(_s("gift_card", seed, "POST", f"/cart/{cart_id}/gift-card", bad, st2, text2, "status",
                  st2 == 404, "unknown code must 404"))
    return out


@journey
async def wishlist(client, rng, seed):
    st, _, text = await _call(client, "GET", "/wishlist/probe")
    if st == 404:
        return []  # feature not deployed
    prods = await _products(client)
    if len(prods) < 2:
        return [_s("wishlist", seed, "GET", "/products", None, 0, "", "status", False, "no products")]
    a, b = rng.sample(prods, 2)
    user = f"u{rng.randint(1, 10**6)}"
    await _call(client, "POST", f"/wishlist/{user}", {"product_id": a["id"]})
    await _call(client, "POST", f"/wishlist/{user}", {"product_id": a["id"]})
    await _call(client, "POST", f"/wishlist/{user}", {"product_id": b["id"]})
    st, ids, text = await _call(client, "GET", f"/wishlist/{user}")
    ok = (st == 200 and isinstance(ids, list) and sorted(ids) == sorted({a["id"], b["id"]}))
    return [_s("wishlist", seed, "GET", f"/wishlist/{user}", None, st, text, "wishlist_unique", ok,
               "no duplicates")]


@journey
async def reviews(client, rng, seed):
    prods = await _products(client)
    if not prods:
        return [_s("reviews", seed, "GET", "/products", None, 0, "", "status", False, "no products")]
    p = rng.choice(prods)
    st0, prev, text0 = await _call(client, "GET", f"/products/{p['id']}/reviews")
    if st0 == 404:
        return []  # feature not deployed
    prev_count = prev.get("count", 0) if isinstance(prev, dict) else 0
    prev_avg = prev.get("avg", 0.0) if isinstance(prev, dict) else 0.0
    r1, r2 = rng.randint(1, 5), rng.randint(1, 5)
    await _call(client, "POST", f"/products/{p['id']}/reviews", {"rating": r1})
    await _call(client, "POST", f"/products/{p['id']}/reviews", {"rating": r2})
    st, body, text = await _call(client, "GET", f"/products/{p['id']}/reviews")
    new_count = prev_count + 2
    expected = round((prev_avg * prev_count + r1 + r2) / new_count, 2)
    ok = (st == 200 and isinstance(body, dict) and body.get("count") == new_count
          and abs(body.get("avg", -99) - expected) <= 0.01)
    out = [_s("reviews", seed, "GET", f"/products/{p['id']}/reviews", None, st, text, "review_avg",
              ok, f"expected count {new_count}, avg {expected}")]
    bad = {"rating": 6}
    st2, _, text2 = await _call(client, "POST", f"/products/{p['id']}/reviews", bad)
    out.append(_s("reviews", seed, "POST", f"/products/{p['id']}/reviews", bad, st2, text2, "status",
                  st2 == 400, "rating outside 1..5 must 400"))
    return out


# ---- runners ---------------------------------------------------------------

async def run_journey(client: httpx.AsyncClient, name: str, rng: random.Random) -> list[Sample]:
    seed = getattr(rng, "seed_value", 0)
    return await JOURNEYS[name](client, rng, seed)


async def run_all_once(base_url: str, seed: int) -> list[Sample]:
    out: list[Sample] = []
    async with httpx.AsyncClient(base_url=base_url, timeout=5.0) as client:
        for name in JOURNEYS:
            out.extend(await run_journey(client, name, _rng_for(seed, name)))
    return out


async def replay_samples(base_url: str, samples: list[Sample]) -> list[Sample]:
    out: list[Sample] = []
    seen: set[tuple[str, int]] = set()
    async with httpx.AsyncClient(base_url=base_url, timeout=5.0) as client:
        for s in samples:
            if s.ok or (s.journey, s.seed) in seen:
                continue
            seen.add((s.journey, s.seed))
            out.extend(await run_journey(client, s.journey, _rng_for(s.seed, s.journey)))
    return out


async def traffic_loop(base_url: str, on_samples: Callable[[list[Sample]], None],
                       stop: asyncio.Event, rps: int = 40, workers: int = 4):
    names = list(JOURNEYS)
    interval = workers / max(rps, 1)
    rng = random.Random()

    async def worker(client: httpx.AsyncClient):
        while not stop.is_set():
            name = rng.choice(names)
            seed = rng.randrange(1 << 31)
            samples = await run_journey(client, name, _rng_for(seed, name))
            on_samples(samples)
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass

    async with httpx.AsyncClient(base_url=base_url, timeout=5.0) as client:
        tasks = [asyncio.create_task(worker(client)) for _ in range(workers)]
        await stop.wait()
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
