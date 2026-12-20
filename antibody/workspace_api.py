"""HTTP routes for workspaces. Only this PC's own dashboard may use them."""
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from antibody.workspaces import WorkspaceError, Workspaces

LOCAL = ("127.0.0.1", "localhost")


class AddBody(BaseModel):
    repo: str
    trusted: bool = False


class CheckBody(BaseModel):
    again: bool = False


def _local_only(request: Request) -> None:
    """These routes show private repos and run code, so refuse other sites and other hosts."""
    origin = request.headers.get("origin")
    if request.url.hostname not in LOCAL or (
            origin is not None and urlsplit(origin).netloc not in
            [f"{h}:{p}" for h in LOCAL for p in (8000, 5173)]):
        raise HTTPException(status_code=403, detail="only available from the local dashboard")


def build_router(spaces: Workspaces) -> APIRouter:
    router = APIRouter(prefix="/workspaces", dependencies=[Depends(_local_only)])

    async def call(coro, status: int = 400):
        try:
            return await coro
        except WorkspaceError as e:
            raise HTTPException(status_code=status, detail=str(e)) from None

    @router.get("")
    async def list_all():
        return {"login": await call(spaces.login(), 503), "workspaces": await spaces.all(),
                "has_model_key": spaces.has_key()}

    @router.get("/repos")
    async def repos():
        return await call(spaces.repos(), 503)

    @router.post("", status_code=201)
    async def add(body: AddBody):
        return await call(spaces.add(body.repo, body.trusted))

    @router.get("/{ws_id}")
    async def one(ws_id: str):
        return await call(spaces.get(ws_id), 404)

    @router.post("/{ws_id}/check", status_code=202)
    async def check(ws_id: str, body: CheckBody):
        await call(spaces.start(ws_id, body.again), 409)
        return await spaces.get(ws_id)

    @router.delete("/{ws_id}", status_code=204)
    async def remove(ws_id: str):
        await call(spaces.remove(ws_id), 409)

    return router
