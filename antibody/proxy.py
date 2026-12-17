import asyncio
import time
from http.cookiejar import CookieJar
from urllib.parse import quote

import httpx
import uvicorn

HOP_HEADERS = {b"host", b"content-length", b"transfer-encoding", b"connection"}


class _NoCookies(CookieJar):
    """Transparent proxy: pass Cookie/Set-Cookie through, never store them."""

    def extract_cookies(self, response, request):
        pass

    def set_cookie(self, cookie):
        pass


class Proxy:
    """Reverse proxy on its own port that forwards to a swappable upstream port."""

    def __init__(self, port: int = 8100, upstream_port: int = 8101, timeout: float = 5.0):
        self.port = port
        self.upstream_port = upstream_port
        self._events: list[tuple[float, bool]] = []
        self._client = httpx.AsyncClient(timeout=timeout, cookies=_NoCookies())
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task | None = None

    def set_upstream(self, port: int) -> None:
        self.upstream_port = port

    @property
    def counters(self) -> dict:
        return {"total": len(self._events), "failed": sum(1 for _, f in self._events if f)}

    def since(self, t: float) -> tuple[int, int]:
        recent = [f for ts, f in self._events if ts >= t]
        return len(recent), sum(1 for f in recent if f)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return
        upstream = self.upstream_port  # read once: in-flight requests finish on the old upstream
        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        headers = [(k, v) for k, v in scope["headers"] if k.lower() not in HOP_HEADERS]
        raw_path = scope.get("raw_path")
        path = raw_path.decode("latin-1") if raw_path else quote(scope["path"])
        qs = scope.get("query_string", b"").decode("latin-1")
        url = f"http://127.0.0.1:{upstream}{path}" + (f"?{qs}" if qs else "")
        failed = False
        try:
            r = await self._client.request(scope["method"], url, headers=headers, content=body)
            status = r.status_code
            resp_body = r.content
            resp_headers = [(k, v) for k, v in r.headers.raw if k.lower() not in HOP_HEADERS]
            failed = status >= 500
        except httpx.HTTPError as e:
            failed = True
            status = 502
            resp_body = f"upstream error: {type(e).__name__}".encode()
            resp_headers = [(b"content-type", b"text/plain")]
        self._events.append((time.time(), failed))
        resp_headers.append((b"content-length", str(len(resp_body)).encode()))
        await send({"type": "http.response.start", "status": status, "headers": resp_headers})
        await send({"type": "http.response.body", "body": resp_body})

    async def start(self) -> None:
        cfg = uvicorn.Config(self, host="127.0.0.1", port=self.port, log_level="warning")
        self._server = uvicorn.Server(cfg)
        self._task = asyncio.create_task(self._server.serve())
        while not self._server.started:
            await asyncio.sleep(0.01)

    async def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._task is not None:
            await self._task
        await self._client.aclose()
