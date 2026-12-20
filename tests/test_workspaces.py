import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from antibody.llm import FakeLLM
from antibody.workspace_api import build_router
from antibody.workspaces import (WorkspaceError, Workspaces, group_findings,
                                 guess_packages, judge, parse_findings, split_files)

BUGGY = "def total(prices):\n    return sum(prices[1:])\n"
TEST = "from calc import total\n\ndef test_total():\n    assert total([1, 2]) == 3\n"
PROJECT_TEST = "from calc import total\n\ndef test_empty():\n    assert total([]) == 0\n"


def _finding(new="    return sum(prices)", test=TEST, path="calc.py", old="    return sum(prices[1:])"):
    return {"title": "Total skips the first price", "why": "The slice starts at 1.",
            "severity": "high", "edits": [{"path": path, "old": old, "new": new}], "test": test}


def _reply(*findings):
    return json.dumps({"findings": list(findings)})


class LocalSpaces(Workspaces):
    """GitHub replaced by a folder, and the project's environment by this one."""
    origin: Path

    async def login(self):
        return "me"

    async def repo_info(self, repo):
        return {"repo": repo, "branch": "main", "private": True}

    def remote(self, repo):
        return str(self.origin)

    async def _setup(self, d, repo, files):
        return Path(sys.executable), ["."], ""


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                   cwd=cwd, check=True, capture_output=True)


def _commit(origin, files, msg="work"):
    for name, text in files.items():
        (origin / name).write_text(text, encoding="utf-8")
    _git(origin, "add", ".")
    _git(origin, "commit", "-qm", msg)


@pytest.fixture
def origin(tmp_path):
    o = tmp_path / "origin"
    o.mkdir()
    _git(o, "init", "-q", "-b", "main")
    _commit(o, {"calc.py": BUGGY, "test_calc.py": PROJECT_TEST})
    return o


def _spaces(tmp_path, origin, replies, n=1):
    s = LocalSpaces("fake", n, llm=FakeLLM(replies), root=tmp_path / "ws")
    s.origin = origin
    return s


async def _check(spaces, again=False):
    ws = await spaces.add("me/shop", trusted=True)
    await spaces.start(ws["id"], again)
    await asyncio.gather(*spaces.tasks)
    return await spaces.get(ws["id"])


def test_finds_and_tests_a_fix(tmp_path, origin):
    spaces = _spaces(tmp_path, origin, [_reply(_finding())], n=3)
    ws = asyncio.run(_check(spaces))
    assert ws["error"] is None
    r = ws["result"]
    assert r["tests"]["status"] == "passed" and r["tests"]["passed"] == 1
    (f,) = r["findings"]  # three agents, one bug
    assert f["status"] == "tested" and f["votes"] == 3
    assert (f["path"], f["line"]) == ("calc.py", 2)
    assert "+    return sum(prices)" in f["diff"]
    assert ws["last_checked"] == r["head"] and ws["job"] is None
    # the project itself is never changed
    assert (origin / "calc.py").read_text() == BUGGY


def test_bad_fixes_are_not_shown(tmp_path, origin):
    replies = [_reply(_finding(new="    return 99")),  # breaks the project's test
               _reply(_finding(test=PROJECT_TEST)),  # its test passes without the fix
               _reply(_finding(path="test_calc.py", old="== 0", new="== 1")),  # edits a test
               _reply(_finding(path="../../evil.py"))]
    ws = asyncio.run(_check(_spaces(tmp_path, origin, replies, n=4)))
    assert ws["result"]["findings"] == []
    assert ws["result"]["rejected"] == 3  # the first two are about the same line


def test_second_check_only_reviews_new_commits(tmp_path, origin):
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply()])
        first = await _check(spaces)
        same = await _check(spaces)
        calls = len(spaces.llm.calls)
        _commit(origin, {"extra.py": "X = 1\n"}, "add extra")
        new = await _check(spaces)
        return first, same, calls, new, spaces.llm.calls[-1]["user"]

    first, same, calls, new, prompt = asyncio.run(go())
    assert set(first["result"]["files"]) == {"calc.py", "test_calc.py"}
    assert "No new commits" in same["result"]["message"] and calls == 1
    assert [f["path"] for f in same["result"]["map"]["files"]] == ["calc.py"]
    assert new["result"]["files"] == ["extra.py"]
    assert [c["subject"] for c in new["result"]["commits"]] == ["add extra"]
    assert "+X = 1" in prompt and "calc.py" in prompt


def test_a_bug_stays_until_its_file_changes(tmp_path, origin):
    async def go():
        # One agent per check: finds the bug, then misses it twice, then reads the fixed file.
        spaces = _spaces(tmp_path, origin, [_reply(_finding()), _reply()])
        seen = [await _check(spaces), await _check(spaces, again=True)]
        _commit(origin, {"extra.py": "X = 1\n"})
        seen.append(await _check(spaces))
        _commit(origin, {"calc.py": "def total(prices):\n    return sum(prices)\n"})
        seen.append(await _check(spaces))
        return [[f.get("earlier", False) for f in w["result"]["findings"]] for w in seen]

    assert asyncio.run(go()) == [[False], [True], [True], []]


def test_failed_agents_do_not_count_as_a_check(tmp_path, origin):
    ws = asyncio.run(_check(_spaces(tmp_path, origin, [RuntimeError("429")])))
    assert ws["last_checked"] is None
    assert "None of the agents" in ws["result"]["message"]


def test_missing_branch_is_reported(tmp_path, origin):
    _git(origin, "branch", "-m", "main", "other")
    ws = asyncio.run(_check(_spaces(tmp_path, origin, [_reply()])))
    assert "git clone failed" in ws["error"] and ws["job"] is None


def test_example_is_in_every_account(tmp_path, origin):
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply()])
        spaces.example = "Team/demo-shop"
        await spaces.add("me/shop", trusted=True)
        listed = await spaces.all()
        assert [(w["repo"], w["example"]) for w in listed] == [
            ("me/shop", False), ("Team/demo-shop", True)]
        with pytest.raises(WorkspaceError):
            await spaces.remove("Team__demo-shop")

        async def no_access(repo):
            raise WorkspaceError("not found")

        async def other():
            return "someone-else"

        spaces.login = other
        assert [w["repo"] for w in await spaces.all()] == ["Team/demo-shop"]
        spaces.login, spaces.repo_info = (lambda: third()), no_access
        assert await spaces.all() == []

    async def third():
        return "third"

    asyncio.run(go())


def test_guess_packages_only_installs_known_names():
    src = ["import os\nimport fastapii\nfrom fastapi import FastAPI\n", "import pandas as pd\n"]
    assert guess_packages(src) == ["fastapi", "httpx", "pandas"]


def test_judge():
    ok, bad = {"a": "pass"}, {"a": "fail"}
    assert judge("fail", "pass", ok, ok)[0] == "tested"
    assert judge(None, None, bad, ok)[0] == "proven"
    assert judge(None, None, ok, ok)[0] == "suggested"
    assert judge("error", "error", None, None)[0] == "suggested"
    assert judge("fail", "pass", ok, bad)[0] == "rejected"
    assert judge("fail", "pass", ok, {})[0] == "rejected"
    assert judge("fail", "fail", ok, ok)[0] == "rejected"


def test_parse_and_group():
    with pytest.raises(ValueError):
        parse_findings("sorry, no")
    with_context = _finding(old=BUGGY.rstrip("\n"), new="def total(prices):\n    return sum(prices)")
    found = parse_findings("```json\n" + _reply(_finding(), with_context, {"title": "x"}) + "\n```")
    assert len(found) == 2
    groups, bad = group_findings([{**f, "agent": i} for i, f in enumerate(found)], {"calc.py": BUGGY})
    assert len(groups) == 1 and bad == 0


def test_routes_are_local_and_need_trust(tmp_path, origin):
    app = FastAPI()
    app.include_router(build_router(_spaces(tmp_path, origin, [_reply()])))
    client = TestClient(app, base_url="http://localhost:8000")
    assert client.get("/workspaces").json()["login"] == "me"
    assert client.get("/workspaces", headers={"host": "evil.example"}).status_code == 403
    body = {"repo": "me/shop", "trusted": True}
    assert client.post("/workspaces", json=body,
                       headers={"origin": "https://evil.example"}).status_code == 403
    assert client.post("/workspaces", json={"repo": "me/shop"}).status_code == 400
    assert client.post("/workspaces", json={"repo": "nope", "trusted": True}).status_code == 400
    assert client.post("/workspaces", json=body).json()["id"] == "me__shop"
    assert client.get("/workspaces/..__..").status_code == 404
    assert client.delete("/workspaces/me__shop").status_code == 204
    assert client.get("/workspaces").json()["workspaces"] == []


def test_remove_refuses_while_checking(tmp_path, origin):
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply()])
        ws = await spaces.add("me/shop", trusted=True)
        await spaces.start(ws["id"])
        with pytest.raises(WorkspaceError):
            await spaces.remove(ws["id"])
        with pytest.raises(WorkspaceError):
            await spaces.start(ws["id"])
        await asyncio.gather(*spaces.tasks)
        await spaces.remove(ws["id"])
        assert await spaces.all() == []

    asyncio.run(go())


def test_large_projects_are_shared_between_agents():
    files = {"a": "x" * 6, "b": "x" * 6, "c": "x" * 4, "d": "x" * 11, "e": None, "f": "x" * 9}
    batches, left_out = split_files(files, most=2, budget=10)
    assert [list(b) for b in batches] == [["a", "c"], ["b"]]
    assert left_out == ["d", "e", "f"]
