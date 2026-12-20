"""Auto-PR: mirror each deploy to a GitHub repo, then open a PR with the verified fix.

On Break, the deployed (buggy) shop is committed to the demo repo's main, as a real deploy
would be. After a heal, the winning patch goes to a branch and a pull request carries the
postmortem; after a rollback, main is reverted and an issue carries it instead. Everything
runs in the background and never delays the heal. Uses the `gh` and `git` CLIs.
"""
import asyncio
import json
import shutil
import uuid
from pathlib import Path
from typing import Callable

from antibody import postmortem
from antibody import settings
from antibody.types import Deploy, HealResult
from antibody.versions import make_version

WORKDIR = Path("runs/tmp/pr-repo")

LINK = f"[Antibody]({settings.SOURCE_URL})" if settings.SOURCE_URL else "Antibody"
RECORDS = Path("runs/prs")

README = f"""# antibody-demo-shop

The live target for {LINK}, a self-healing deploy
loop.

Every **Break My App** in the Antibody dashboard commits a feature deploy that carries a real
bug to `main` here, the way a late-night deploy would land. Antibody catches the bug from live
traffic, has a swarm of agents write a patch, proves it through a set of gates (including tests the
agents never saw), and hot-swaps it in front of traffic. Then it opens a pull request on this
repo with the verified patch and a postmortem, so a human can review and merge it in the
morning.

If no patch passes, Antibody reverts `main` and opens an issue with the postmortem instead.
"""


class PRError(Exception):
    pass


async def _run(*args: str, cwd: Path | None = None, timeout: float = 90.0) -> str:
    proc = await asyncio.create_subprocess_exec(
        *args, cwd=str(cwd) if cwd else None,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise PRError(f"{args[0]} {args[1]} timed out") from None
    text = out.decode(errors="replace")
    if proc.returncode != 0:
        raise PRError(f"{args[0]} {args[1]} failed: {text.strip()[-400:]}")
    return text


def _sync_shop(src_shop: Path, dst_shop: Path) -> None:
    """Make dst_shop hold exactly src_shop's .py files."""
    dst_shop.mkdir(parents=True, exist_ok=True)
    for p in dst_shop.glob("*.py"):
        if not (src_shop / p.name).exists():
            p.unlink()
    for p in src_shop.glob("*.py"):
        shutil.copyfile(p, dst_shop / p.name)


def load_record(incident_id: str, records: Path = RECORDS) -> dict | None:
    p = Path(records) / f"{incident_id}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return None


async def setup_repo(repo: str, base: Path) -> str:
    """Create the demo repo with the base shop and a README, unless it already exists."""
    try:
        await _run("gh", "repo", "view", repo, "--json", "url")
        return f"https://github.com/{repo} already exists"
    except PRError:
        pass
    seed = Path("runs/tmp") / f"pr-seed-{uuid.uuid4().hex[:8]}"
    (seed / "shop").mkdir(parents=True)
    _sync_shop(Path(base) / "shop", seed / "shop")
    (seed / "README.md").write_text(README, encoding="utf-8")
    (seed / ".gitignore").write_text("__pycache__/\n*.db\n", encoding="utf-8")
    await _run("git", "init", "-q", "-b", "main", cwd=seed)
    await _run("git", "add", "-A", cwd=seed)
    await _run("git", "commit", "-q", "-m", "Initial shop: catalog, search, cart, checkout",
               cwd=seed)
    await _run("gh", "repo", "create", repo, "--public", "--source", str(seed), "--push",
               "--description", "Live demo target for Antibody: buggy deploys in, verified fix PRs out")
    shutil.rmtree(seed, ignore_errors=True)
    return f"created https://github.com/{repo}"


class PRBot:
    def __init__(self, repo: str, base: Path, emit: Callable[..., None],
                 workdir: Path = WORKDIR, records: Path = RECORDS):
        self.repo = repo
        self.base = Path(base)
        self.emit = emit
        self.workdir = Path(workdir)
        self.records = Path(records)
        self._lock = asyncio.Lock()
        self._synced = False
        self._deployed: set[str] = set()
        self._tasks: set[asyncio.Task] = set()

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def on_deploy(self, deploy: Deploy, title: str) -> None:
        self._spawn(self._push_deploy(deploy, title))

    def after_heal(self, result: HealResult, title: str) -> None:
        self._spawn(self._open(result, title))

    async def drain(self) -> None:
        if self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def _git(self, *args: str) -> str:
        return await _run("git", *args, cwd=self.workdir)

    async def _ensure_clone(self) -> None:
        if self._synced:
            return
        if (self.workdir / ".git").is_dir():
            await self._git("fetch", "-q", "origin")
            await self._git("checkout", "-q", "-B", "main", "origin/main")
        else:
            if self.workdir.exists():
                shutil.rmtree(self.workdir)
            self.workdir.parent.mkdir(parents=True, exist_ok=True)
            await _run("gh", "repo", "clone", self.repo, str(self.workdir), "--", "-q")
        self._synced = True

    async def _commit(self, message: str) -> bool:
        await self._git("add", "-A", "shop")
        status = await self._git("status", "--porcelain", "shop")
        if not status.strip():
            return False
        await self._git("commit", "-q", "-m", message)
        return True

    async def _push_deploy(self, deploy: Deploy, title: str) -> None:
        async with self._lock:
            try:
                await self._ensure_clone()
                await self._git("checkout", "-q", "main")
                _sync_shop(deploy.version_dir / "shop", self.workdir / "shop")
                await self._commit(f"Deploy: {title}\n\nDeploy {deploy.id}, shipped by Antibody's "
                                   "Break My App.")
                await self._git("push", "-q", "origin", "main")
                self._deployed.add(deploy.id)
            except (PRError, OSError) as e:
                self._synced = False
                self.emit("pr", status="failed", deploy_id=deploy.id, error=str(e)[:300])

    async def _open(self, result: HealResult, title: str) -> None:
        inc = result.incident
        self.emit("pr", status="opening", incident=inc.id,
                  kind="pr" if result.winner else "issue")
        async with self._lock:
            try:
                if result.deploy.id not in self._deployed:
                    raise PRError("the deploy never reached the demo repo")
                body = self.workdir.parent / f"pr-body-{inc.id}.md"
                body.write_text(postmortem.render(result, title), encoding="utf-8")
                headline = postmortem.title_line(result, title)
                if result.winner is not None:
                    fixed = make_version(result.deploy.version_dir, result.winner.edits,
                                         f"pr-{uuid.uuid4().hex[:10]}")
                    branch = f"antibody/fix-{inc.id}"
                    await self._git("checkout", "-q", "-B", branch, "main")
                    _sync_shop(fixed / "shop", self.workdir / "shop")
                    await self._commit(f"{headline}\n\nVerified through gates V1-V5 by Antibody. "
                                       f"Incident {inc.id}.")
                    await self._git("push", "-q", "-f", "-u", "origin", branch)
                    await self._git("checkout", "-q", "main")
                    out = await _run("gh", "pr", "create", "--repo", self.repo, "--base", "main",
                                     "--head", branch, "--title", headline,
                                     "--body-file", str(body))
                    kind = "pr"
                else:
                    await self._git("checkout", "-q", "main")
                    _sync_shop(self.base / "shop", self.workdir / "shop")
                    await self._commit(f"Revert: {title} deploy\n\nAntibody could not verify a fix "
                                       f"for incident {inc.id}; rolled back.")
                    await self._git("push", "-q", "origin", "main")
                    out = await _run("gh", "issue", "create", "--repo", self.repo,
                                     "--title", headline, "--body-file", str(body))
                    kind = "issue"
                url = next((ln.strip() for ln in reversed(out.splitlines())
                            if ln.strip().startswith("https://")), "")
                record = {"incident": inc.id, "kind": kind, "url": url, "repo": self.repo,
                          "title": headline}
                self.records.mkdir(parents=True, exist_ok=True)
                (self.records / f"{inc.id}.json").write_text(json.dumps(record, indent=2),
                                                            encoding="utf-8")
                self.emit("pr", status="opened", **record)
            except (PRError, OSError) as e:
                self._synced = False
                try:
                    await self._git("checkout", "-q", "-f", "main")
                except (PRError, OSError):
                    pass
                self.emit("pr", status="failed", incident=inc.id, error=str(e)[:300])
