"""Dashboard API: page, SSE events, Break button, incident evidence."""
import asyncio
import difflib
import json
import os
import random
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse, PlainTextResponse,
                               StreamingResponse)
from fastapi.staticfiles import StaticFiles

from antibody import evidence, plant, postmortem
from antibody.edits import EditError
from antibody.inject import NoVisibleMutant, build_planted_deploy, list_features, load_feature
from antibody.pr import load_record
from antibody.types import HealResult
from antibody.workspace_api import build_router
from antibody.workspaces import Workspaces

STATIC = Path(__file__).resolve().parent / "static"
ALLOWED_ORIGINS = ("http://127.0.0.1:8000", "http://localhost:8000",
                   "http://127.0.0.1:5173", "http://localhost:5173")  # 5173: vite dev server
STALE_CUSTOMER_S = 2.0


def _cross_origin(request: Request) -> JSONResponse | None:
    origin = request.headers.get("origin")
    if origin is not None and origin not in ALLOWED_ORIGINS:
        return JSONResponse({"error": "cross-origin request refused"}, status_code=403)
    return None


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

    app.include_router(build_router(Workspaces(
        antibody.model, antibody.n, antibody.llm,
        example=os.environ.get("ANTIBODY_PR_REPO", ""))))

    assets = STATIC / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/favicon.svg")
    def favicon():
        return FileResponse(STATIC / "favicon.svg")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return HTMLResponse(
            (STATIC / "index.html").read_text(encoding="utf-8"),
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
                    if not (ev.get("stage") == "customer"
                            and time.time() - ev.get("ts", 0) > STALE_CUSTOMER_S):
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

    def _start(deploy=None) -> None:
        async def run():
            try:
                await antibody.break_once(random.Random(), _already_busy=True, deploy=deploy)
            except Exception as e:  # noqa: BLE001
                antibody.events.put_nowait({"stage": "error", "error": f"{type(e).__name__}: {e}"})
                antibody.busy = False

        asyncio.create_task(run())

    @app.post("/break")
    async def break_app(request: Request):
        if (refused := _cross_origin(request)) is not None:
            return refused
        if antibody.busy:
            return JSONResponse({"busy": True}, status_code=409)
        antibody.busy = True
        _start()
        return JSONResponse({"incident": "pending"}, status_code=202)

    @app.get("/config")
    def config():
        return {
            "model": antibody.model,
            "agents": antibody.n,
            "has_model_key": bool(os.environ.get("FIREWORKS_API_KEY")),
            "pr_repo": antibody.pr.repo if antibody.pr is not None else None,
            "features": [{"feature": f, "title": load_feature(f, base_dir / "deploys")[0]}
                         for f in list_features(base_dir / "deploys")],
        }

    @app.get("/plant/{feature}")
    def plant_menu(feature: str):
        if feature not in list_features(base_dir / "deploys"):
            raise HTTPException(status_code=404, detail="unknown feature")
        return plant.menu(base_dir, feature)

    @app.post("/plant")
    async def plant_bug(request: Request):
        if (refused := _cross_origin(request)) is not None:
            return refused
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "send a JSON body"}, status_code=400)
        feature = body.get("feature") if isinstance(body, dict) else None
        if feature not in list_features(base_dir / "deploys"):
            return JSONResponse({"error": "unknown feature"}, status_code=400)
        if antibody.busy:
            return JSONResponse({"busy": True}, status_code=409)
        antibody.busy = True
        try:
            custom = body.get("custom")
            if isinstance(custom, dict):
                edit = plant.custom_edit(base_dir, feature, str(custom.get("path", "")),
                                         int(custom.get("line", 0)), str(custom.get("text", "")))
                op = "custom"
            else:
                edit, op = plant.site_edit(base_dir, feature, str(body.get("site_id", "")))
            deploy = await build_planted_deploy(base_dir, feature, edit, op, random.Random())
        except (plant.PlantError, NoVisibleMutant, EditError, ValueError) as e:
            antibody.busy = False
            return JSONResponse({"error": str(e)}, status_code=422)
        except Exception as e:  # noqa: BLE001
            antibody.busy = False
            return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)
        _start(deploy)
        return JSONResponse({"incident": "pending", "line": deploy.mutant.line,
                             "path": deploy.mutant.path}, status_code=202)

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
        try:
            _, feature_edits = load_feature(res.deploy.feature, base_dir / "deploys")
            data["sources"] = plant.apply_in_memory(plant.base_sources(base_dir),
                                                    feature_edits + [res.deploy.mutant.edit])
        except (EditError, OSError):
            data["sources"] = {}
        data["pr"] = load_record(incident_id)
        return data

    @app.get("/incidents/{incident_id}/postmortem")
    def incident_postmortem(incident_id: str):
        path = inc_dir / f"{incident_id}.json"
        if not path.exists():
            raise HTTPException(status_code=404, detail="incident not found")
        res = evidence.load(path)
        try:
            title = load_feature(res.deploy.feature, base_dir / "deploys")[0]
        except Exception:  # noqa: BLE001
            title = res.deploy.feature
        return PlainTextResponse(postmortem.render(res, title),
                                 media_type="text/markdown; charset=utf-8")

    return app
