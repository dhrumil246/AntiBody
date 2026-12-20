"""Sign-in, separate accounts, pull requests, history and the container rules."""
import asyncio
import subprocess
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from antibody.auth import Auth, build_auth_router
from antibody.github import GitHub
from antibody.sandbox import Sandbox, safe_requirements
from antibody.workspace_api import build_router
from antibody.workspaces import WorkspaceError, pull_request_text
from tests.test_workspaces import (BUGGY, _check, _commit, _finding, _reply, _spaces,
                                   origin)  # noqa: F401 - origin is a fixture

URL = "https://antibody.example"


class FakeGitHub(GitHub):
    def __init__(self, token, login, user_id):
        super().__init__(token)
        self.me = {"login": login, "id": user_id}

    async def user(self):
        return self.me


class FakeAuth(Auth):
    users = {"ann": 1, "bob": 2}

    async def exchange(self, code, verifier):
        return FakeGitHub(f"token-{code}", code, self.users[code])

    async def revoke(self, github):
        self.revoked = github.token


def _client(app):
    return TestClient(app, base_url=URL, follow_redirects=False)


def _sign_in(client, who):
    to = client.get("/auth/login").headers["location"]
    q = parse_qs(urlsplit(to).query)
    assert q["redirect_uri"] == [f"{URL}/auth/callback"] and q["code_challenge_method"] == ["S256"]
    return client.get("/auth/callback", params={"state": q["state"][0], "code": who})


@pytest.fixture
def hosted(tmp_path, origin):  # noqa: F811
    auth = FakeAuth("id", "secret", URL)
    spaces = _spaces(tmp_path, origin, [_reply(_finding())])

    async def login_of(self):
        return (await self.github.user())["login"]

    type(spaces).login, before = login_of, type(spaces).login
    app = FastAPI()
    app.include_router(build_auth_router(auth))
    app.include_router(build_router(spaces, auth))
    yield app, auth, spaces
    type(spaces).login = before


def test_accounts_are_kept_apart(hosted):
    app, auth, _ = hosted
    ann, bob = _client(app), _client(app)
    assert ann.get("/workspaces").status_code == 401
    r = _sign_in(ann, "ann")
    assert r.status_code == 303 and "token" not in str(r.headers)
    cookie = r.headers["set-cookie"]
    assert "__Host-antibody=" in cookie and "HttpOnly" in cookie and "Secure" in cookie
    _sign_in(bob, "bob")
    body = {"repo": "me/shop", "trusted": True}
    assert ann.post("/workspaces", json=body).status_code == 201
    assert ann.get("/workspaces").json()["login"] == "ann"
    assert len(ann.get("/workspaces").json()["workspaces"]) == 1
    assert bob.get("/workspaces").json()["workspaces"] == []
    for path in ("", "/history", "/history/1"):
        assert bob.get(f"/workspaces/me__shop{path}").status_code == 404
    assert bob.post("/workspaces/me__shop/pull", json={"finding": "x"}).status_code == 409
    assert ann.post("/workspaces", json=body, headers={"origin": "https://evil"}).status_code == 403
    assert ann.post("/auth/logout", headers={"origin": "https://evil"}).status_code == 403
    assert ann.post("/auth/logout").status_code == 204
    assert auth.revoked == "token-ann"
    assert ann.get("/workspaces").status_code == 401 and bob.get("/workspaces").status_code == 200


def test_sign_in_cannot_be_forged_or_reused(hosted):
    app, auth, _ = hosted
    ann, eve = _client(app), _client(app)
    state = parse_qs(urlsplit(ann.get("/auth/login").headers["location"]).query)["state"][0]
    # someone else's browser cannot finish it, and a used link is dead
    for who in (eve, ann):
        r = who.get("/auth/callback", params={"state": state, "code": "ann"})
        assert r.headers["location"] == "/?view=signin&error=expired"
        assert who.get("/workspaces").status_code == 401
    assert ann.get("/auth/callback").headers["location"].endswith("error=cancelled")
    _sign_in(ann, "ann")
    for s in auth.sessions.values():
        s.expires = 0
    assert ann.get("/workspaces").status_code == 401
    auth.allowed = {"bob"}
    ann = _client(app)
    assert _sign_in(ann, "ann").headers["location"].endswith("error=guest")
    assert ann.get("/workspaces").status_code == 401
    assert "token" not in repr(list(auth.sessions.values())).replace("GitHub(token)", "")


def test_visitors_cannot_run_typed_code_on_the_server(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from antibody.server import create_app
    monkeypatch.setenv("GITHUB_CLIENT_ID", "id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "secret")
    monkeypatch.setenv("ANTIBODY_PUBLIC_URL", URL)
    monkeypatch.setattr("antibody.server.Auth", FakeAuth)
    ab = SimpleNamespace(incidents_dir=tmp_path, base=".", model="m", n=1, llm=None, busy=False, pr=None)
    c = _client(create_app(ab, base="."))
    assert c.get("/config").json()["hosted"] is True
    feature = c.get("/config").json()["features"][0]["feature"]
    body = {"feature": feature, "custom": {"path": "shop/app.py", "line": 1, "text": "import os"}}
    assert c.post("/plant", json=body).status_code == 401 == c.post("/break").status_code
    _sign_in(c, "ann")
    assert c.get("/config").json()["login"] == "ann"
    assert c.post("/plant", json=body).status_code == 403
    assert c.post("/break", headers={"origin": "https://evil"}).status_code == 403
    assert ab.busy is False


def test_settings_fail_closed():
    with pytest.raises(SystemExit):
        Auth("id", "", URL)
    with pytest.raises(SystemExit):
        Auth("id", "secret", "http://antibody.example")


def _pr_spaces(tmp_path, origin, can_push=True):  # noqa: F811
    spaces = _spaces(tmp_path, origin, [_reply(_finding())])
    spaces.github = FakeGitHub(None, "me", 7)
    made = []

    async def info(repo):
        return {"repo": repo, "branch": "main", "private": True, "can_push": can_push}

    async def create(repo, branch, base, title, body):
        made.append((repo, branch, base, title, body))
        return {"url": f"https://github.com/{repo}/pull/1", "number": 1}

    spaces.repo_info, spaces.create_pull = info, create
    return spaces, made


def _show(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True).stdout.decode()


def test_pull_request_contains_only_the_fix(tmp_path, origin):  # noqa: F811
    (origin / "calc.py").write_bytes(BUGGY.replace("\n", "\r\n").encode())
    _commit(origin, {"notes.txt": "x"})

    async def go():
        spaces, made = _pr_spaces(tmp_path, origin)
        ws = await _check(spaces)
        assert made == []  # checking alone never opens anything
        fid = ws["result"]["findings"][0]["id"]
        ws = await spaces.open_pull_request("me__shop", fid)
        again = await spaces.open_pull_request("me__shop", fid)
        return ws, again, made, await spaces.history("me__shop")

    ws, again, made, history = asyncio.run(go())
    ((repo, branch, base, title, body),) = made  # a second click opens nothing new
    assert ws["result"]["findings"][0]["pr"]["number"] == 1 == again["result"]["findings"][0]["pr"]["number"]
    assert history[0]["findings"][0]["pr"]["number"] == 1
    assert branch.startswith("antibody/total-skips-the-first-price-") and base == "main"
    assert _show(origin, "diff", "--name-only", "main", branch).split() == ["calc.py"]
    assert _show(origin, "diff", "--numstat", "main", branch).split()[:2] == ["1", "1"]  # CRLF kept
    assert _show(origin, "log", "-1", "--format=%an %ae", branch).strip() == \
        "me 7+me@users.noreply.github.com"
    assert "Co-Authored" not in _show(origin, "log", "-1", "--format=%B", branch)
    assert not list((tmp_path / "ws" / "me" / "me__shop").glob("pr-*"))


def test_pull_request_is_refused_when_it_should_be(tmp_path, origin):  # noqa: F811
    async def go():
        spaces, made = _pr_spaces(tmp_path, origin, can_push=False)
        fid = (await _check(spaces))["result"]["findings"][0]["id"]
        with pytest.raises(WorkspaceError, match="can't push"):
            await spaces.open_pull_request("me__shop", fid)
        spaces, made = _pr_spaces(tmp_path, origin)
        _commit(origin, {"extra.py": "X = 1\n"})
        with pytest.raises(WorkspaceError, match="newer commits"):
            await spaces.open_pull_request("me__shop", fid)
        with pytest.raises(WorkspaceError, match="no longer"):
            await spaces.open_pull_request("me__shop", "nope")

        async def fails(*_):
            raise WorkspaceError("GitHub refused this")

        ws = await _check(spaces)
        spaces.create_pull = fails
        with pytest.raises(WorkspaceError, match="refused"):
            await spaces.open_pull_request("me__shop", ws["result"]["findings"][0]["id"])
        assert made == []

    asyncio.run(go())
    assert "antibody/" not in _show(origin, "branch", "--list")


def test_pull_request_text_cannot_mention_or_close():
    title, body = pull_request_text({"title": "ping @team\nfixes #1", "why": "<img> @all",
                                     "path": "a.py", "line": 1, "proof": "p", "test": "x = '```'"})
    assert "@team" not in title and "#1" not in title and "\n" not in title
    assert "@all" not in body and "<img>" not in body and "````python" in body


def test_history_keeps_each_check(tmp_path, origin):  # noqa: F811
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(_finding()), _reply()])
        await _check(spaces)
        await _check(spaces)  # nothing new: not a check worth keeping
        _commit(origin, {"calc.py": "def total(prices):\n    return sum(prices)\n"}, "repair")
        await _check(spaces)
        h = await spaces.history("me__shop")
        with pytest.raises(WorkspaceError):
            await spaces.past_check("me__shop", "../../workspace")
        return h, await spaces.past_check("me__shop", h[1]["id"])

    h, first = asyncio.run(go())
    assert [len(c["findings"]) for c in h] == [0, 1]
    assert h[0]["commits"][0]["subject"] == "repair"
    assert first["findings"][0]["diff"] and first["map"]["files"]


def test_hosted_limits(tmp_path, origin):  # noqa: F811
    async def go():
        mine = _spaces(tmp_path, origin, [_reply()]).for_account(FakeGitHub("t", "ann", 1), 1)
        mine.origin = origin
        ws = await mine.add("me/shop", True)
        import time
        mine.started = [time.time()] * 20
        with pytest.raises(WorkspaceError, match="checks a day"):
            await mine.start(ws["id"])

    asyncio.run(go())


def test_only_plain_packages_are_installed():
    safe, refused = safe_requirements([
        "fastapi==0.1  # note", "uvicorn[standard]>=0.2,<1", "a; python_version < '3.9'", "",
        "-e .", "--index-url http://evil", "git+https://x/y", "pkg @ https://evil/x.whl", "./here"])
    assert len(safe) == 3 and len(refused) == 5


def _docker_ready():
    try:
        return subprocess.run(["docker", "image", "inspect", "python:3.12-slim"],
                              capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.mark.skipif(not _docker_ready(), reason="needs Docker and the python:3.12-slim image")
def test_container_really_is_locked_down(tmp_path):
    (tmp_path / "test_escape.py").write_text('''
import os, socket, pytest

def test_runs_the_project():
    assert os.path.exists("test_escape.py")

def test_no_network():
    with pytest.raises(OSError):
        socket.create_connection(("1.1.1.1", 443), timeout=3)

def test_cannot_change_the_source_or_packages():
    for p in ("/src/x", "/env/x", "/etc/x"):
        with pytest.raises(OSError):
            open(p, "w")

def test_is_nobody_special():
    assert os.getuid() == 10001
    # GPG_KEY is the public signing key id that the Python image itself sets
    assert not any(("KEY" in k and k != "GPG_KEY") or "TOKEN" in k for k in os.environ)
''')

    async def go():
        box, volume = Sandbox(), "antibody-test-volume"
        try:
            assert await box.install(volume, ["idna"], 300) == ""
            good = await box.pytest(volume, tmp_path, ["."], None, 60)
            (tmp_path / "test_escape.py").write_text("while True: pass\n")
            stuck = await box.pytest(volume, tmp_path, ["."], None, 8)
            return good, stuck
        finally:
            await box.remove(volume)

    (report, output, timed_out), stuck = asyncio.run(go())
    assert not timed_out and b'tests="4"' in report and "4 passed" in output, output
    assert stuck[2]
    left = subprocess.run(["docker", "ps", "-aq", "--filter", "name=antibody-"], capture_output=True)
    assert left.stdout.strip() == b""
