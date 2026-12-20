import asyncio
import subprocess
from pathlib import Path

from antibody import evidence, pr

ROOT = Path(__file__).resolve().parent.parent


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _first(healed: bool):
    for p in sorted((ROOT / "runs/incidents").glob("*.json")):
        res = evidence.load(p)
        if (res.winner is not None) == healed:
            return res
    raise AssertionError


def test_deploy_then_fix_pr_against_local_remote(tmp_path, monkeypatch):
    """git runs for real against a local bare repo; only the gh calls are stubbed."""
    remote = tmp_path / "remote.git"
    _git("init", "-q", "--bare", "-b", "main", str(remote), cwd=tmp_path)
    seed = tmp_path / "seed"
    (seed / "shop").mkdir(parents=True)
    pr._sync_shop(ROOT / "shop", seed / "shop")
    _git("init", "-q", "-b", "main", cwd=seed)
    _git("add", "-A", cwd=seed)
    _git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base", cwd=seed)
    _git("remote", "add", "origin", str(remote), cwd=seed)
    _git("push", "-q", "origin", "main", cwd=seed)
    work = tmp_path / "work"
    _git("clone", "-q", str(remote), str(work), cwd=tmp_path)
    _git("config", "user.name", "t", cwd=work)
    _git("config", "user.email", "t@t", cwd=work)

    gh_calls = []
    real_run = pr._run

    async def fake_run(*args, cwd=None, timeout=90.0):
        if args[0] == "gh":
            gh_calls.append(args)
            return "https://github.com/o/r/pull/7\n"
        return await real_run(*args, cwd=cwd, timeout=timeout)

    monkeypatch.setattr(pr, "_run", fake_run)
    res = _first(True)
    # rebuild the deployed (buggy) version dir the evidence describes
    from antibody.inject import load_feature
    from antibody.versions import make_version
    _, fe = load_feature(res.deploy.feature, ROOT / "deploys")
    res.deploy.version_dir = make_version(ROOT, fe + [res.deploy.mutant.edit],
                                          f"prtest-{res.incident.id}")
    events = []
    bot = pr.PRBot("o/r", ROOT, lambda stage, **kw: events.append(kw), workdir=work,
                   records=tmp_path / "prs")

    async def go():
        bot.on_deploy(res.deploy, "Wishlist")
        bot.after_heal(res, "Wishlist")
        await bot.drain()

    asyncio.run(go())
    assert events[-1]["status"] == "opened", events
    assert events[-1]["url"] == "https://github.com/o/r/pull/7"
    assert any(c[1:3] == ("pr", "create") for c in gh_calls)
    log = subprocess.run(["git", "log", "--all", "--format=%s"], cwd=remote,
                         capture_output=True, text=True).stdout
    assert "Deploy: Wishlist" in log and "Antibody fix: Wishlist" in log
    assert pr.load_record(res.incident.id, tmp_path / "prs")["kind"] == "pr"
