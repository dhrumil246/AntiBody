import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from antibody import settings
from antibody.llm import FakeLLM
from antibody.workspace_api import build_router
from antibody.workspaces import (WorkspaceError, Workspaces, group_findings,
                                 guess_packages, judge, parse_findings, run_pytest,
                                 split_files)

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
               _reply(_finding(path="../../evil.py", old="import os"))]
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
    assert first["result"]["files"] == ["calc.py"]  # tests are only shown as context
    assert "No new commits" in same["result"]["message"] and calls == 1
    assert [f["path"] for f in same["result"]["map"]["files"]] == ["calc.py"]
    assert new["result"]["files"] == ["extra.py"]
    assert [c["subject"] for c in new["result"]["commits"]] == ["add extra"]
    assert "+X = 1" in prompt and "calc.py" in prompt


def test_only_the_last_commits(tmp_path, origin):
    async def go():
        for i in range(3):
            _commit(origin, {f"part{i}.py": f"X = {i}\n"}, f"part {i}")
        spaces = _spaces(tmp_path, origin, [_reply()])
        ws = await spaces.add("me/shop", trusted=True)

        async def check(commits=None, whole=False):
            await spaces.start(ws["id"], False, commits, whole)
            await asyncio.gather(*spaces.tasks)
            return await spaces.get(ws["id"])

        some = await check(2)
        assert some["result"]["files"] == ["part1.py", "part2.py"]
        assert [c["subject"] for c in some["result"]["commits"]] == ["part 2", "part 1"]
        assert some["result"]["partial"] and not some["last_checked"]
        # The rest was never read, so a normal check still reads the whole project.
        whole = await check()
        assert "calc.py" in whole["result"]["files"] and whole["last_checked"]
        # Now it was: looking at the last commit again leaves nothing out.
        again = await check(1)
        assert again["result"]["files"] == ["part2.py"] and not again["result"]["partial"]
        # The entire repo can be read again at any time.
        assert "calc.py" in (await check(whole=True))["result"]["files"]
        # More commits than there are means everything.
        assert "calc.py" in (await check(50))["result"]["files"]
    asyncio.run(go())


def test_a_second_agent_can_drop_a_tested_bug(tmp_path, origin):
    no = '{"real": false, "reason": "the code already checks this"}'
    ws = asyncio.run(_check(_spaces(tmp_path, origin, [_reply(_finding()), no])))
    assert ws["result"]["findings"] == []
    assert "already checks this" in ws["result"]["thrown_out"][0]["reason"]
    yes = '{"real": true, "reason": "it is"}'
    ws = asyncio.run(_check(_spaces(tmp_path / "2", origin, [_reply(_finding()), yes])))
    assert "second agent" in ws["result"]["findings"][0]["proof"]


def test_a_fix_in_the_wrong_file_is_moved_to_the_right_one():
    from antibody.types import Edit
    from antibody.workspaces import find_file
    sources = {"calc.py": "def total(p):\n    return sum(p[1:])\n", "other.py": "x = 1\n"}
    f = find_file({"edits": [Edit("lib/calc.py", "sum(p[1:])", "sum(p)")]}, sources)
    assert f["edits"][0].path == "calc.py"
    f = find_file({"edits": [Edit("lib/calc.py", "nowhere", "x")]}, sources)
    assert f["edits"][0].path == "lib/calc.py"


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


def test_agents_read_while_the_project_is_prepared(tmp_path, origin):
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(_finding())])
        read = asyncio.Event()
        ask = spaces.llm.complete

        async def complete(*a, **k):
            read.set()
            return await ask(*a, **k)

        async def setup(d, repo, files):
            await asyncio.wait_for(read.wait(), 5)  # fails if the agents wait for the packages
            return Path(sys.executable), ["."], ""

        spaces.llm.complete, spaces._setup = complete, setup
        return await _check(spaces)

    r = asyncio.run(go())["result"]
    assert r["untested"] == "" and [f["status"] for f in r["findings"]] == ["tested"]


def test_an_inexact_fix_goes_back_once(tmp_path, origin, monkeypatch):
    monkeypatch.setattr(settings, "DOUBLE_CHECK", False)  # counts calls to the model
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(_finding(old="    return sum(price[1:])")),
                                            _reply(_finding())])
        return await _check(spaces), spaces.llm.calls

    ws, calls = asyncio.run(go())
    assert [f["status"] for f in ws["result"]["findings"]] == ["tested"]
    assert len(calls) == 2 and "character for character" in calls[1]["user"]


def test_failing_tests_get_their_own_agents(tmp_path, origin):
    _commit(origin, {"test_calc.py": TEST})

    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(), _reply(_finding(test=""))])
        return await _check(spaces), spaces.llm.calls

    ws, calls = asyncio.run(go())
    assert [f["status"] for f in ws["result"]["findings"]] == ["proven"]
    assert "Failing tests" not in calls[0]["user"] and "test_calc.py::test_total" in calls[1]["user"]


def test_code_is_still_read_when_nothing_can_be_tested(tmp_path, origin, monkeypatch):
    monkeypatch.setattr(settings, "DOUBLE_CHECK", False)  # counts calls to the model
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(_finding()), _reply(_finding()), _reply()])
        works = spaces._setup

        async def broken(d, repo, files):
            raise WorkspaceError("Docker is not answering")

        spaces._setup = broken
        first = await _check(spaces)
        spaces._setup = works
        return first, await _check(spaces), await _check(spaces)

    first, second, third = asyncio.run(go())
    assert first["error"] is None and first["last_checked"] is None
    r = first["result"]
    assert r["untested"] == "Docker is not answering" and r["tests"] is None
    (f,) = r["findings"]
    assert f["status"] == "suggested" and "Docker is not answering" in f["proof"]
    (f,) = second["result"]["findings"]  # checked again, now with tests
    assert f["status"] == "tested" and second["last_checked"]
    assert third["result"]["message"] == "No new commits since the last check."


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


def test_test_names_do_not_depend_on_the_folder(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[tool.pytest.ini_options]\ntestpaths = ["elsewhere"]\n')
    names = []
    for copy in ("one", "two"):
        (tmp_path / copy).mkdir()
        (tmp_path / copy / "test_a.py").write_text("def test_ok():\n    pass\n")
        names.append(asyncio.run(run_pytest(Path(sys.executable), tmp_path / copy, ["."]))["cases"])
    assert names[0] == names[1] == {"test_a::test_ok": "pass"}
