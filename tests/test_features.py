"""Live view of a check, one pull request for all fixes, and watching for new pushes.

All with a fake AI model: no AI credits are used."""
import asyncio
import json
import subprocess

from test_workspaces import BUGGY, TEST, _check, _commit, _finding, _git, _reply, _spaces, origin  # noqa: F401

TAX = "def tax(amount):\n    return amount * 0\n"
TAX_TEST = "from tax import tax\n\ndef test_tax():\n    assert tax(100) == 20\n"
TAX_FIX = {"title": "Tax is always zero", "why": "It multiplies by 0.", "severity": "high",
           "edits": [{"path": "tax.py", "old": "    return amount * 0", "new": "    return amount * 0.2"}],
           "test": TAX_TEST}


def test_the_live_view_follows_every_agent_and_fix(tmp_path, origin):
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(_finding(), _finding(new="    return 99"))], n=2)
        seen = {}
        live = spaces._live

        def keep(ws, **info):
            seen.update(info)
            live(ws, **info)

        spaces._live = keep
        return await _check(spaces), seen["race"]

    ws, race = asyncio.run(go())
    assert len(race["agents"]) == 2
    assert all(a["state"] == "done" and a["found"] == 2 and a["seconds"] is not None for a in race["agents"])
    assert all(a["files"] == ["calc.py"] and a["focus"] for a in race["agents"])
    states = sorted(f["state"] for f in race["fixes"])
    assert states == ["tested"]  # both ideas change the same line, so they are one bug
    assert ws["result"]["findings"][0]["status"] == "tested"


def _two_bugs(tmp_path, origin):
    _commit(origin, {"tax.py": TAX})
    spaces = _spaces(tmp_path, origin, [_reply(_finding(), TAX_FIX)])
    pulls = []

    async def info(repo):
        return {"repo": repo, "branch": "main", "private": True, "can_push": True}

    async def create_pull(repo, branch, base, title, body):
        pulls.append({"branch": branch, "title": title, "body": body})
        return {"url": f"https://example.com/pull/{len(pulls)}", "number": len(pulls)}

    async def author():
        return {"login": "me", "id": 1}

    spaces.repo_info, spaces.create_pull, spaces._author = info, create_pull, author
    return spaces, pulls


def test_one_pull_request_carries_every_tested_fix(tmp_path, origin):
    async def go():
        spaces, pulls = _two_bugs(tmp_path, origin)
        ws = await _check(spaces)
        assert sorted(f["status"] for f in ws["result"]["findings"]) == ["tested", "tested"]
        ws = await spaces.open_pull_request(ws["id"])
        return ws, pulls

    ws, pulls = asyncio.run(go())
    (pull,) = pulls
    assert pull["title"] == "Fix 2 bugs found by Antibody"
    assert "Tax is always zero" in pull["body"] and "Total skips the first price" in pull["body"]
    assert all(f["pr"]["number"] == 1 for f in ws["result"]["findings"])
    show = lambda path: subprocess.run(["git", "show", f"{pull['branch']}:{path}"], cwd=origin,  # noqa: E731
                                       capture_output=True, text=True, check=True).stdout
    assert "sum(prices)" in show("calc.py") and "amount * 0.2" in show("tax.py")


def test_one_pull_request_needs_two_fixes(tmp_path, origin):
    async def go():
        spaces, _ = _two_bugs(tmp_path, origin)
        ws = await _check(spaces)
        one = ws["result"]["findings"][0]["id"]
        await spaces.open_pull_request(ws["id"], one)
        try:
            await spaces.open_pull_request(ws["id"])
        except Exception as e:  # noqa: BLE001
            return str(e)

    assert "not two tested fixes" in asyncio.run(go())


def test_a_watched_workspace_checks_new_pushes_and_comments(tmp_path, origin):
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(_finding())])
        posted = []

        async def post(ws, result):
            posted.append(result["head"])
            return "https://example.com/comment/1"

        spaces.post_comment = post
        ws = await _check(spaces)
        assert await spaces.look_for_pushes() == []  # not watched
        await spaces.configure(ws["id"], watch=True, comment=True)
        assert await spaces.look_for_pushes() == []  # nothing new
        _commit(origin, {"notes.txt": "new\n"})
        assert await spaces.look_for_pushes() == [ws["id"]]
        await asyncio.gather(*spaces.tasks)
        return await spaces.get(ws["id"]), posted

    ws, posted = asyncio.run(go())
    assert ws["watch"] and ws["comment"]
    assert posted == [ws["result"]["head"]] and ws["result"]["comment"].endswith("/comment/1")


def test_the_comment_lists_new_bugs_only(tmp_path):
    from antibody.workspaces import commit_comment
    found = {"title": "Total @team skips #1", "path": "calc.py", "line": 2, "status": "tested"}
    text = commit_comment({"findings": [found, {**found, "title": "old one", "earlier": True}]},
                          "http://example.com")
    assert "found 1 possible bug." in text and "old one" not in text
    assert "@team" not in text and "#1" not in text  # nobody gets pinged, no issue gets closed
    assert "(http://example.com)" in text
    assert "no bugs" in commit_comment({"findings": []})
