"""Dashboard API: page, SSE events, Break button, incident evidence."""
import asyncio
import difflib
import json
import random
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from antibody import evidence
from antibody.inject import load_feature
from antibody.types import HealResult

STATIC = Path(__file__).resolve().parent / "static"


def _summary(result: HealResult, feature_title: str = "") -> dict:
    return {
        "id": result.incident.id,
        "feature": result.deploy.feature,
        "feature_title": feature_title,
        "operator": result.deploy.mutant.operator,
        "file": f"{result.deploy.mutant.path}:{result.deploy.mutant.line}",
        "healed": result.winner is not None,
        "winner": result.winner.agent if result.winner else None,
        "timings": result.timings,
        "failed_requests": result.failed_requests,
        "total_requests": result.total_requests,
        "detected_at": result.incident.detected_at,
    }


def _winner_diff(result: HealResult) -> str:
    if result.winner is None:
        return ""
    parts = []
    for e in result.winner.edits:
        parts.append("".join(difflib.unified_diff(
            e.old.splitlines(keepends=True), e.new.splitlines(keepends=True),
            fromfile=f"a/{e.path}", tofile=f"b/{e.path}")))
    return "".join(parts)


def create_app(antibody, incidents_dir: Path | None = None, base: Path | None = None) -> FastAPI:
    app = FastAPI(title="Antibody")
    inc_dir = Path(incidents_dir) if incidents_dir else antibody.incidents_dir
    base_dir = Path(base) if base else antibody.base

    assets = STATIC / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/favicon.svg")
    def favicon():
        return FileResponse(STATIC / "favicon.svg")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return HTMLResponse(
            (STATIC / "index.html").read_text(),
            headers={"Content-Security-Policy":
                     "default-src 'self'; script-src 'self'; "
                     "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                     "img-src 'self' data:; font-src 'self' data:"},
        )

    @app.get("/events")
    async def events():
        async def stream():
            prev_total = antibody.proxy.counters["total"]
            prev_t = time.time()
            while True:
                try:
                    ev = await asyncio.wait_for(antibody.events.get(), timeout=1.0)
                    yield f"data: {json.dumps(ev)}\n\n"
                except asyncio.TimeoutError:
                    pass
                now = time.time()
                if now - prev_t >= 0.9:
                    c = antibody.proxy.counters
                    rps = (c["total"] - prev_total) / (now - prev_t)
                    tick = {"stage": "tick", "total": c["total"], "failed": c["failed"],
                            "rps": round(rps, 1)}
                    prev_total, prev_t = c["total"], now
                    yield f"data: {json.dumps(tick)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/break")
    async def break_app(request: Request):
        origin = request.headers.get("origin")
        if origin is not None and origin not in ("http://127.0.0.1:8000", "http://localhost:8000"):
            return JSONResponse({"error": "cross-origin request refused"}, status_code=403)
        if antibody.busy:
            return JSONResponse({"busy": True}, status_code=409)
        antibody.busy = True

        async def run():
            try:
                await antibody.break_once(random.Random(), _already_busy=True)
            except Exception as e:  # noqa: BLE001
                antibody.events.put_nowait({"stage": "error", "error": f"{type(e).__name__}: {e}"})
                antibody.busy = False

        asyncio.create_task(run())
        return JSONResponse({"incident": "pending"}, status_code=202)

    @app.get("/incidents")
    def incidents():
        out = []
        for p in sorted(inc_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
            try:
                res = evidence.load(p)
            except Exception:  # noqa: BLE001
                continue
            title = ""
            try:
                title = load_feature(res.deploy.feature, base_dir / "deploys")[0]
            except Exception:  # noqa: BLE001
                pass
            out.append(_summary(res, title))
        return out

    @app.get("/incidents/{incident_id}")
    def incident_detail(incident_id: str):
        path = inc_dir / f"{incident_id}.json"
        if not path.exists():
            raise HTTPException(status_code=404, detail="incident not found")
        res = evidence.load(path)
        title = ""
        try:
            title = load_feature(res.deploy.feature, base_dir / "deploys")[0]
        except Exception:  # noqa: BLE001
            pass
        data = res.to_dict()
        data["models"] = sorted({c.model for c in res.candidates} | (
            {res.winner.model} if res.winner else set()))
        data["summary"] = _summary(res, title)
        data["winner_diff"] = _winner_diff(res)
        return data

    return app
