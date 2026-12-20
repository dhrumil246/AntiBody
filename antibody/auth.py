"""Sign in with GitHub, for when Antibody is hosted for many people.

Off unless GITHUB_CLIENT_ID is set; without it Antibody is a local tool that uses the `gh`
sign-in of this PC. Sessions and GitHub tokens are kept in memory only: they are never written
to disk, and a restart signs everyone out.
"""
import base64
import hashlib
import os
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, Response

from antibody import settings
from antibody.github import GitHub, WorkspaceError

SESSION_S = settings.SESSION_HOURS * 3600
PENDING_S = 600
MAX_PENDING = 1000


class SignInError(Exception):
    """A sign-in that did not work. The code becomes a message in frontend/src/lib/account.js."""


@dataclass
class Session:
    github: GitHub = field(repr=False)
    login: str
    user_id: int
    expires: float


class Auth:
    def __init__(self, client_id: str, client_secret: str, public_url: str,
                 allowed: set[str] | None = None):
        url = urlsplit(public_url)
        if not client_secret or not url.hostname:
            raise SystemExit("Sign-in needs GITHUB_CLIENT_SECRET and ANTIBODY_PUBLIC_URL in .env")
        if url.scheme != "https" and url.hostname not in ("localhost", "127.0.0.1"):
            raise SystemExit("ANTIBODY_PUBLIC_URL must start with https://")
        self.client_id, self._secret = client_id, client_secret
        self.public_url = f"{url.scheme}://{url.netloc}"
        self.allowed = {a.lower() for a in allowed or ()}
        self.secure = url.scheme == "https"
        self.cookie = "__Host-antibody" if self.secure else "antibody_session"
        self.sessions: dict[str, Session] = {}
        self._pending: dict[str, tuple[str, str, float]] = {}  # state -> (browser, verifier, until)

    @classmethod
    def from_env(cls) -> "Auth | None":
        client_id = os.environ.get("GITHUB_CLIENT_ID", "")
        if not client_id:
            return None
        allowed = os.environ.get("ANTIBODY_ALLOWED_USERS", "")
        return cls(client_id, os.environ.get("GITHUB_CLIENT_SECRET", ""),
                   os.environ.get("ANTIBODY_PUBLIC_URL", ""),
                   {a.strip() for a in allowed.split(",") if a.strip()})

    def session(self, request: Request) -> Session | None:
        s = self.sessions.get(request.cookies.get(self.cookie, ""))
        return s if s and s.expires > time.time() else None

    def require(self, request: Request) -> Session:
        s = self.session(request)
        if s is None:
            raise HTTPException(status_code=401, detail="Sign in with GitHub first")
        return s

    def _cookie(self, response: Response, name: str, value: str, seconds: int) -> None:
        response.set_cookie(name, value, max_age=seconds, httponly=True, secure=self.secure,
                            samesite="lax", path="/")

    def start(self, browser: str) -> str:
        """The GitHub page that asks the visitor for access."""
        now = time.time()
        self._pending = {k: v for k, v in self._pending.items() if v[2] > now}
        if len(self._pending) >= MAX_PENDING:
            raise SignInError("busy")
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        self._pending[state] = (browser, verifier, now + PENDING_S)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
        return "https://github.com/login/oauth/authorize?" + urlencode({
            "client_id": self.client_id, "redirect_uri": f"{self.public_url}/auth/callback",
            "scope": "repo", "state": state, "code_challenge": challenge.decode(),
            "code_challenge_method": "S256"})

    async def exchange(self, code: str, verifier: str) -> GitHub:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.post(
                    "https://github.com/login/oauth/access_token",
                    headers={"Accept": "application/json"},
                    data={"client_id": self.client_id, "client_secret": self._secret, "code": code,
                          "redirect_uri": f"{self.public_url}/auth/callback",
                          "code_verifier": verifier})
                token = r.json().get("access_token")
        except (httpx.HTTPError, ValueError):
            token = None
        if not token:
            raise SignInError("github")
        return GitHub(token)

    async def revoke(self, github: GitHub) -> None:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.request(
                    "DELETE", f"https://api.github.com/applications/{self.client_id}/token",
                    auth=(self.client_id, self._secret), json={"access_token": github.token})
        except httpx.HTTPError:
            pass  # the session is gone either way

    async def finish(self, state: str, browser: str, code: str) -> str:
        """Turn GitHub's answer into a session. Returns the session id."""
        owner, verifier, until = self._pending.pop(state, ("", "", 0.0))
        if not browser or not secrets.compare_digest(owner, browser) or until < time.time():
            raise SignInError("expired")
        github = await self.exchange(code, verifier)
        try:
            user = await github.user()
        except WorkspaceError:
            raise SignInError("github") from None
        if self.allowed and user["login"].lower() not in self.allowed:
            await self.revoke(github)
            raise SignInError("guest")
        now = time.time()
        self.sessions = {k: s for k, s in self.sessions.items() if s.expires > now}
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = Session(github, user["login"], user["id"], now + SESSION_S)
        return sid


def build_auth_router(auth: Auth) -> APIRouter:
    router = APIRouter(prefix="/auth")
    browser_cookie = f"{auth.cookie}-start"

    def failed(code: str) -> RedirectResponse:
        return RedirectResponse(f"/?view=signin&error={code}", status_code=303)

    @router.get("/login")
    async def login():
        browser = secrets.token_urlsafe(24)
        try:
            response = RedirectResponse(auth.start(browser), status_code=303)
        except SignInError as e:
            return failed(str(e))
        auth._cookie(response, browser_cookie, browser, PENDING_S)
        return response

    @router.get("/callback")
    async def callback(request: Request, state: str = "", code: str = ""):
        back = RedirectResponse("/?view=workspaces", status_code=303)
        try:
            if not code:  # the visitor pressed Cancel on GitHub
                raise SignInError("cancelled")
            sid = await auth.finish(state, request.cookies.get(browser_cookie, ""), code)
            auth._cookie(back, auth.cookie, sid, SESSION_S)
        except SignInError as e:
            back = failed(str(e))
        back.delete_cookie(browser_cookie, path="/", secure=auth.secure, httponly=True)
        return back

    @router.post("/logout", status_code=204)
    async def logout(request: Request):
        if request.headers.get("origin", auth.public_url) != auth.public_url:
            raise HTTPException(status_code=403, detail="cross-origin request refused")
        session = auth.sessions.pop(request.cookies.get(auth.cookie, ""), None)
        if session:
            await auth.revoke(session.github)
        response = Response(status_code=204)
        response.delete_cookie(auth.cookie, path="/", secure=auth.secure, httponly=True)
        return response

    return router
