import asyncio
import time

import httpx
import uvicorn

from antibody.proxy import Proxy


async def _stub(port: int, text: str):
    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        body = text.encode()
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"text/plain")]})
        await send({"type": "http.response.body", "body": body})

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    return server, task


async def _shutdown(server, task):
    server.should_exit = True
    await task


def test_forwards_to_upstream():
    async def go():
        s, t = await _stub(8195, "hello")
        p = Proxy(port=8194, upstream_port=8195)
        await p.start()
        try:
            async with httpx.AsyncClient() as c:
                r = await c.get("http://127.0.0.1:8194/anything?x=1")
            assert r.status_code == 200 and r.text == "hello"
            assert p.counters == {"total": 1, "failed": 0}
        finally:
            await p.stop()
            await _shutdown(s, t)

    asyncio.run(go())


def test_switch_upstream_mid_stream_no_errors():
    async def go():
        sa, ta = await _stub(8195, "a")
        sb, tb = await _stub(8196, "b")
        p = Proxy(port=8194, upstream_port=8195)
        await p.start()
        try:
            async with httpx.AsyncClient() as c:
                async def one(i):
                    r = await c.get("http://127.0.0.1:8194/")
                    return r.status_code, r.text

                tasks = [asyncio.create_task(one(i)) for i in range(200)]
                for i in range(20):
                    p.set_upstream(8196 if p.upstream_port == 8195 else 8195)
                    await asyncio.sleep(0.005)
                results = await asyncio.gather(*tasks)
            assert all(code == 200 and text in ("a", "b") for code, text in results)
            assert p.counters["failed"] == 0
            assert p.counters["total"] == 200
        finally:
            await p.stop()
            await _shutdown(sa, ta)
            await _shutdown(sb, tb)

    asyncio.run(go())


def test_dead_upstream_counts_failed_502():
    async def go():
        p = Proxy(port=8194, upstream_port=8199)
        await p.start()
        try:
            t0 = time.time()
            async with httpx.AsyncClient() as c:
                r = await c.get("http://127.0.0.1:8194/")
            assert r.status_code == 502
            assert p.counters == {"total": 1, "failed": 1}
            assert p.since(t0) == (1, 1)
            assert p.since(time.time() + 1) == (0, 0)
        finally:
            await p.stop()

    asyncio.run(go())
