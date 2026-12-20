"""GitHub for one account: the `gh` sign-in of this PC, or the token of a visitor who signed in."""
import asyncio
import json
import os
import time
from pathlib import Path

import httpx

API = "https://api.github.com"


class WorkspaceError(Exception):
    """A problem to show to the user as it is."""


class CommandTimeout(WorkspaceError):
    pass


async def run(*args: str, cwd: Path | None = None, env: dict | None = None,
              timeout: float = 120.0, stdin: bytes | None = None) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of a command, without a shell."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *args, cwd=str(cwd) if cwd else None, env=env,
            stdin=asyncio.subprocess.DEVNULL if stdin is None else asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except FileNotFoundError:
        raise WorkspaceError(f"{args[0]} is not installed") from None
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
    except asyncio.TimeoutError:
        raise CommandTimeout(f"{Path(args[0]).stem} took too long and was stopped") from None
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def _explain(status: int, message: str) -> str:
    if status == 401:
        return "GitHub no longer accepts this sign-in. Sign in again"
    if status == 404:
        return "GitHub can't find that repo, or your account can't open it"
    if status == 403:
        return f"GitHub refused this: {message[:200]}"
    return f"GitHub request failed: {message[:200]}"


class GitHub:
    """With a token, only that token is used and never the PC's own sign-in."""

    def __init__(self, token: str | None = None):
        self.token = token
        self._user: tuple[dict, float] | None = None

    def __repr__(self) -> str:  # keep the token out of logs and tracebacks
        return f"GitHub({'token' if self.token else 'gh'})"

    async def api(self, path: str, method: str = "GET", body: dict | None = None):
        if self.token:
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    r = await client.request(method, f"{API}/{path}", json=body, headers={
                        "Authorization": f"Bearer {self.token}",
                        "Accept": "application/vnd.github+json", "User-Agent": "antibody"})
            except httpx.HTTPError as e:
                raise WorkspaceError(f"Could not reach GitHub ({type(e).__name__})") from None
            if r.status_code >= 400:
                try:
                    message = str(r.json().get("message", ""))
                except ValueError:
                    message = ""
                raise WorkspaceError(_explain(r.status_code, message))
            return r.json() if r.content else None
        args = ["gh", "api", "-X", method, path]
        data = None
        if body is not None:
            args += ["--input", "-"]
            data = json.dumps(body).encode()
        code, out, err = await run(*args, timeout=30.0, stdin=data)
        if code != 0:
            if "auth login" in err:
                raise WorkspaceError("Not signed in to GitHub. Run: gh auth login")
            status = next((s for s in (401, 403, 404) if f"HTTP {s}" in err), 0)
            raise WorkspaceError(_explain(status, err.strip()))
        return json.loads(out) if out.strip() else None

    async def user(self) -> dict:
        """{"login", "id"}; asked again every few minutes, as `gh` can switch accounts."""
        if self._user is None or time.time() - self._user[1] > 300:
            u = await self.api("user")
            self._user = ({"login": u["login"], "id": u["id"]}, time.time())
        return self._user[0]

    async def git(self, *args: str, cwd: Path | None = None, timeout: float = 120.0) -> str:
        # Use this account only, and fail instead of opening a login window.
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
        helper = "!gh auth git-credential"
        if self.token:
            # Passed in the environment: a command line can be read by other programs.
            env["ANTIBODY_GIT_TOKEN"] = self.token
            helper = '!f() { echo username=x-access-token; echo "password=$ANTIBODY_GIT_TOKEN"; }; f'
        code, out, err = await run(
            "git", "-c", "credential.helper=", "-c", f"credential.https://github.com.helper={helper}",
            *args, cwd=cwd, env=env, timeout=timeout)
        if code != 0:
            name = next((a for a in args if not a.startswith("-") and "=" not in a), "")
            raise WorkspaceError(f"git {name} failed: {err.strip()[-300:]}")
        return out
