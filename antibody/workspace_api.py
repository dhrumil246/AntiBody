"""HTTP routes for workspaces.

Local: only this PC's own dashboard may use them. Hosted: each signed-in visitor gets their own
workspaces, and nobody else's.
"""
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from antibody import settings
from antibody.auth import Auth
from antibody.workspaces import MAX_COMMITS, WorkspaceError, Workspaces

LOCAL = ("127.0.0.1", "localhost")


class AddBody(BaseModel):
    repo: str
    trusted: bool = False


class CheckBody(BaseModel):
    again: bool = False
    whole: bool = False  # the entire repo, also what earlier checks have read
    commits: int | None = Field(None, ge=1, le=MAX_COMMITS)  # only the last few commits


class PullBody(BaseModel):
    finding: str | None = None  # None: one pull request with every tested fix


class ConfigureBody(BaseModel):
    watch: bool | None = None
    comment: bool | None = None


def _local_only(request: Request) -> None:
    """These routes show private repos and run code, so refuse other sites and other hosts."""
    origin = request.headers.get("origin")
    if request.url.hostname not in LOCAL or (
            origin is not None and urlsplit(origin).netloc not in
            [f"{h}:{p}" for h in LOCAL for p in (settings.PORT, settings.DEV_PORT)]):
        raise HTTPException(status_code=403, detail="only available from the local dashboard")


def build_router(spaces: Workspaces, auth: Auth | None = None) -> APIRouter:
    router = APIRouter(prefix="/workspaces")

    def account(request: Request) -> Workspaces:
        if auth is None:
            _local_only(request)
            return spaces
        if request.headers.get("origin", auth.public_url) != auth.public_url:
            raise HTTPException(status_code=403, detail="cross-origin request refused")
        s = auth.require(request)
        return spaces.for_account(s.github, s.user_id)

    Mine = Depends(account)

    async def call(coro, status: int = 400):
        try:
            return await coro
        except WorkspaceError as e:
            raise HTTPException(status_code=status, detail=str(e)) from None

    @router.get("")
    async def list_all(mine: Workspaces = Mine):
        return {"login": await call(mine.login(), 503), "workspaces": await call(mine.all(), 503),
                "has_model_key": mine.has_key(), "hosted": auth is not None,
                "isolated": mine.sandbox is not None}

    @router.get("/repos")
    async def repos(mine: Workspaces = Mine):
        return await call(mine.repos(), 503)

    @router.post("", status_code=201)
    async def add(body: AddBody, mine: Workspaces = Mine):
        return await call(mine.add(body.repo, body.trusted))

    @router.get("/{ws_id}")
    async def one(ws_id: str, mine: Workspaces = Mine):
        return await call(mine.get(ws_id), 404)

    @router.post("/{ws_id}/check", status_code=202)
    async def check(ws_id: str, body: CheckBody, mine: Workspaces = Mine):
        await call(mine.start(ws_id, body.again, body.commits, body.whole), 409)
        return await mine.get(ws_id)

    @router.get("/{ws_id}/history")
    async def history(ws_id: str, mine: Workspaces = Mine):
        return await call(mine.history(ws_id), 404)

    @router.get("/{ws_id}/history/{check_id}")
    async def past_check(ws_id: str, check_id: str, mine: Workspaces = Mine):
        return await call(mine.past_check(ws_id, check_id), 404)

    @router.post("/{ws_id}/pull", status_code=201)
    async def pull(ws_id: str, body: PullBody, mine: Workspaces = Mine):
        return await call(mine.open_pull_request(ws_id, body.finding), 409)

    @router.patch("/{ws_id}")
    async def configure(ws_id: str, body: ConfigureBody, mine: Workspaces = Mine):
        return await call(mine.configure(ws_id, body.watch, body.comment), 404)

    @router.delete("/{ws_id}", status_code=204)
    async def remove(ws_id: str, mine: Workspaces = Mine):
        await call(mine.remove(ws_id), 409)

    return router
