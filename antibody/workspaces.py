"""Workspaces: check a GitHub project's new commits, and propose fixes that were tested first.

Each account has its own workspaces and clones under runs/workspaces/ (gitignored). Nothing is
pushed until the user asks for a pull request. Checking a project runs its code: on this machine
in local use, so it must be marked as trusted, and in a locked-down container when hosted.
"""
import ast
import asyncio
import copy
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time
import tomllib
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

from antibody import llm as llm_mod
from antibody.edits import EditError, apply_edits
from antibody.github import GitHub, WorkspaceError
from antibody.github import run as _exec
from antibody.project_map import build_map
from antibody.runner import ENV_ALLOWLIST
from antibody.sandbox import Sandbox, safe_requirements
from antibody.types import Edit

ROOT = Path("runs/workspaces")
PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "review.md"
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+$")
SKIP_DIRS = {"node_modules", "site-packages", "venv", ".venv", "env", "vendor", "build", "dist"}
# Installed when a project imports them but lists no dependencies. Only names whose package is
# called the same, so a typo in someone's import can never install an unknown package.
WELL_KNOWN = {"fastapi", "flask", "django", "starlette", "pydantic", "requests", "httpx",
              "sqlalchemy", "numpy", "pandas", "click", "jinja2"}
SOURCE_BUDGET = 120_000  # characters of source sent to each agent
TEST_TIMEOUT = 300.0
INSTALL_TIMEOUT = 600.0
AGENT_TIMEOUT = 60.0
MAX_GROUPS = 8  # distinct bugs tested per check
MAX_TRIES = 3  # fixes tried per bug
MAX_HISTORY = 30  # checks kept per workspace
# Limits for a hosted Antibody, where strangers share one machine and one AI bill.
HOSTED_WORKSPACES = 10
HOSTED_CHECKS_PER_DAY = 20
HOSTED_REPO_KB = 200_000

FOCUS = [
    "Compare the new code with what its names, callers and comments say it should do.",
    "Check boundary values: zero, empty, negative, the first and last item, off-by-one.",
    "Check None, missing keys, missing rows and wrong types.",
    "Check arithmetic, rounding, units, comparisons and boolean logic.",
    "Check error handling: swallowed errors, wrong status codes, state left half-changed.",
    "Check callers of changed functions that may no longer match them.",
    "Check input that a user controls: injection, path handling, missing permission checks.",
    "Check shared state, mutation of arguments, caching, ordering and async mistakes.",
]


def _safe_env() -> dict:
    """This process's environment without anything that looks like a secret."""
    return {k: v for k, v in os.environ.items()
            if not re.search(r"KEY|TOKEN|SECRET|PASSWORD", k, re.IGNORECASE)}


def _rmtree(path: Path) -> None:
    def writable_then_retry(fn, p, _exc):  # git marks its objects read-only on Windows
        os.chmod(p, stat.S_IWRITE)
        fn(p)

    if path.exists():
        shutil.rmtree(path, onexc=writable_then_retry)


def is_test_file(path: str) -> bool:
    p = PurePosixPath(path)
    return (p.name.startswith("test_") or p.name.endswith("_test.py") or p.name == "conftest.py"
            or "tests" in p.parts[:-1] or "test" in p.parts[:-1])


def guess_packages(sources: list[str]) -> list[str]:
    """Well-known packages that these files import."""
    found = {m for s in sources
             for m in re.findall(r"^\s*(?:from|import)\s+(\w+)", s, re.MULTILINE)} & WELL_KNOWN
    if found & {"fastapi", "starlette"}:
        found.add("httpx")  # their test client needs it
    return sorted(found)


def _reviewable(path: str) -> bool:
    return path.endswith(".py") and not SKIP_DIRS.intersection(PurePosixPath(path).parts)


# ---- agents


def split_files(files: dict[str, str | None], most: int, budget: int = SOURCE_BUDGET
                ) -> tuple[list[dict[str, str]], list[str]]:
    """Pack files into at most `most` batches of `budget` characters. Returns (batches, left out)."""
    batches: list[dict[str, str]] = []
    left_out = []
    for path, text in files.items():
        if text is None or len(text) > budget:
            left_out.append(path)
            continue
        for b in batches:
            if sum(map(len, b.values())) + len(text) <= budget:
                b[path] = text
                break
        else:
            if len(batches) < most:
                batches.append({path: text})
            else:
                left_out.append(path)
    return batches, left_out


def parse_findings(text: str) -> list[dict]:
    dec = json.JSONDecoder()
    for m in re.finditer(r"{", text):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("findings"), list):
            break
    else:
        raise ValueError("The reply was cut short or not in the expected format.")
    out = []
    for f in obj["findings"]:
        if not isinstance(f, dict) or not isinstance(f.get("edits"), list):
            continue
        edits = [Edit(e["path"], e["old"], e["new"]) for e in f["edits"]
                 if isinstance(e, dict) and e.get("old")
                 and all(isinstance(e.get(k), str) for k in ("path", "old", "new"))]
        if not edits or len(edits) != len(f["edits"]):
            continue
        sev = f.get("severity")
        out.append({"title": str(f.get("title") or "Possible bug")[:200],
                    "why": str(f.get("why") or "")[:800],
                    "severity": sev if sev in ("high", "medium", "low") else "medium",
                    "edits": edits,
                    "test": f["test"] if isinstance(f.get("test"), str) else ""})
    return out


def locate(finding: dict, sources: dict[str, str]) -> tuple[str, int, int] | None:
    """(path, first line, last line) of the first edit, or None if any edit is not allowed."""
    for e in finding["edits"]:
        if e.path not in sources or is_test_file(e.path) or sources[e.path].count(e.old) != 1:
            return None
    e = finding["edits"][0]
    # Skip the unchanged lines an edit carries for context, so equal bugs land on equal lines.
    old, new = e.old.split("\n"), e.new.split("\n")
    skip = 0
    while skip < min(len(old), len(new)) - 1 and old[skip] == new[skip]:
        skip += 1
    tail = 0
    while tail < min(len(old), len(new)) - skip - 1 and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    first = sources[e.path][:sources[e.path].index(e.old)].count("\n") + 1
    return e.path, first + skip, first + len(old) - 1 - tail


def group_findings(findings: list[dict], sources: dict[str, str]) -> tuple[list[list[dict]], int]:
    """Group findings that change the same lines. Returns (groups, findings with bad edits)."""
    groups: list[list[dict]] = []
    bad = 0
    for f in findings:
        at = locate(f, sources)
        if at is None:
            bad += 1
            continue
        f["path"], f["line"], f["end"] = at
        for g in groups:
            if g[0]["path"] == f["path"] and g[0]["line"] <= f["end"] and f["line"] <= g[0]["end"]:
                g.append(f)
                break
        else:
            groups.append([f])
    rank = {"high": 0, "medium": 1, "low": 2}
    groups.sort(key=lambda g: (-len({f["agent"] for f in g}), min(rank[f["severity"]] for f in g)))
    return groups, bad


def build_prompt(primary: dict[str, str], context: dict[str, str], diff: str, tests: dict,
                 focus: str) -> str:
    parts = [f"Focus hint: {focus}"]
    if diff:
        parts.append(f"\n## What changed since the last check\n```diff\n{diff}\n```")
    if tests["failing"]:
        parts.append("\n## Failing tests\n" + "\n".join(tests["failing"][:20])
                     + "\n" + tests["output"])
    for title, files in (("Files to review", primary), ("Other project files (context)", context)):
        if files:
            parts.append(f"\n## {title}")
            parts += [f"### {p}\n```python\n{src}\n```" for p, src in files.items()]
    return "\n".join(parts)


# ---- running a project's tests


def _read_junit(data: bytes) -> dict[str, str]:
    """test id -> pass | fail | error | skip"""
    out = {}
    for case in ET.fromstring(data).iter("testcase"):
        kinds = {c.tag for c in case}
        state = ("fail" if "failure" in kinds else "error" if "error" in kinds
                 else "skip" if "skipped" in kinds else "pass")
        out["::".join(x for x in (case.get("classname"), case.get("name")) if x)] = state
    return out


async def run_pytest(python: Path, root: Path, extra_path: list[str],
                     target: str | None = None) -> dict:
    """Run pytest in root with no secrets in the environment. cases is None if it could not run."""
    scratch = root.parent / f"{root.name}-{uuid.uuid4().hex[:6]}"
    home = scratch / "home"
    home.mkdir(parents=True)
    report, log = scratch / "report.xml", scratch / "output.txt"
    env = {k: os.environ[k] for k in ENV_ALLOWLIST if k in os.environ}
    env.update(HOME=str(home.resolve()), USERPROFILE=str(home.resolve()),
               PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
               PYTHONPATH=os.pathsep.join(str((root / p).resolve()) for p in extra_path))
    args = [str(python), "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider",
            f"--basetemp={(scratch / 'tmp').resolve()}", f"--junitxml={report.resolve()}"]
    if target:
        args.append(target)
    timed_out = False
    with open(log, "wb") as f:  # a file, so a child process left behind cannot block us
        proc = await asyncio.create_subprocess_exec(
            *args, cwd=str(root), env=env, stdin=asyncio.subprocess.DEVNULL, stdout=f, stderr=f)
        try:
            await asyncio.wait_for(proc.wait(), timeout=TEST_TIMEOUT)
        except asyncio.TimeoutError:
            timed_out = True
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
    output = log.read_text(encoding="utf-8", errors="replace")[-3000:]
    cases = None
    if not timed_out and report.exists():
        try:
            cases = _read_junit(report.read_bytes())
        except ET.ParseError:
            pass
    return {"cases": cases, "output": output, "timed_out": timed_out}


def summarize_tests(run: dict) -> dict:
    cases = run["cases"]
    failing = sorted(k for k, v in (cases or {}).items() if v in ("fail", "error"))
    passed = sum(v == "pass" for v in (cases or {}).values())
    if run["timed_out"]:
        status = "timeout"
    elif cases is None:
        status = "error"
    elif not cases:
        status = "none"
    else:
        status = "failed" if failing else "passed"
    return {"status": status, "passed": passed, "failing": failing,
            "output": run["output"] if status in ("failed", "error") else ""}


def _single(run: dict) -> str:
    states = set((run["cases"] or {}).values())
    if "fail" in states:
        return "fail"
    return "pass" if states == {"pass"} else "error"


def judge(before: str | None, after: str | None, base: dict | None, fixed: dict | None
          ) -> tuple[str, str]:
    """Decide on one fix. before/after: the agent's own test; base/fixed: the project's tests."""
    if base and fixed is None:
        return "rejected", "the project's tests stopped running"
    bad = ("fail", "error")
    base, fixed = base or {}, fixed or {}
    broke = [t for t, v in fixed.items() if v in bad and base.get(t) not in bad]
    lost = [t for t, v in base.items() if v == "pass" and t not in fixed]
    if broke or lost:
        return "rejected", "it broke the project's tests"
    if before == "pass":
        return "rejected", "its own test passed without the fix"
    if after == "fail":
        return "rejected", "its own test still failed with the fix"
    repaired = [t for t, v in base.items() if v in bad and fixed.get(t) == "pass"]
    if repaired:
        return "proven", f"fixes {len(repaired)} failing project test{'s' * (len(repaired) > 1)}"
    if after == "pass":
        # The agent wrote both the fix and this test, so a wrong idea of the rule passes too.
        return "tested", "it passes a test the agent wrote; check that the test is right"
    return "suggested", "no test could prove this one, so read it before using it"


# ---- workspaces


def apply_exact(root: Path, edits: list[Edit]) -> None:
    """Apply edits for a commit: unlike apply_edits, this keeps the file's own line endings."""
    for e in edits:
        data = (root / e.path).read_bytes().decode("utf-8")
        old, new = e.old.replace("\r\n", "\n"), e.new.replace("\r\n", "\n")
        if "\r\n" in data:
            old, new = old.replace("\n", "\r\n"), new.replace("\n", "\r\n")
        if data.count(old) != 1:
            raise WorkspaceError("The code changed since this check. Check new work first")
        (root / e.path).write_bytes(data.replace(old, new).encode("utf-8"))


def _quiet(text: str) -> str:
    """Text from an agent, unable to mention people or close issues on GitHub."""
    return text.replace("@", "@\u200b").replace("#", "#\u200b").replace("<", "&lt;")


def pull_request_text(finding: dict) -> tuple[str, str]:
    title = " ".join(_quiet(finding["title"]).split())[:120]
    parts = [_quiet(finding["why"]), f"**Where:** `{finding['path']}`, line {finding['line']}",
             f"**How it was checked:** {finding['proof']}."]
    if finding["test"].strip():
        fence = "`" * max(3, 1 + max(map(len, re.findall("`+", finding["test"])), default=0))
        parts.append("<details><summary>The test the agent wrote</summary>\n\n"
                     f"{fence}python\n{finding['test'].strip()}\n{fence}\n\n</details>")
    parts.append("Found by Antibody. Please review it before merging.")
    return f"Fix: {title}", "\n\n".join(p for p in parts if p)


class Workspaces:
    """One account's workspaces. for_account() gives others the same settings and limits."""

    def __init__(self, model: str, n: int, llm=llm_mod, root: Path = ROOT, example: str = "",
                 github: GitHub | None = None, sandbox: Sandbox | None = None):
        self.model, self.n, self.llm, self.root = model, n, llm, Path(root)
        self.example = example  # a repo every account gets as a ready-made workspace
        self.github = github or GitHub()
        self.sandbox = sandbox
        self.folder = ""  # set for a hosted account
        self.jobs: dict[str, dict] = {}  # workspace id -> progress of the running check
        self.started: list[float] = []  # when this account started its recent checks
        self.opening: set[tuple[str, str]] = set()  # pull requests being created
        self.tasks: set[asyncio.Task] = set()
        self.slots = asyncio.Semaphore(2)  # checks at once, shared by all accounts
        self._accounts: dict[int, Workspaces] = {}

    def for_account(self, github: GitHub, user_id: int) -> "Workspaces":
        """The workspaces of a signed-in visitor, kept apart by GitHub's permanent account id."""
        mine = self._accounts.get(user_id)
        if mine is None:
            mine = copy.copy(self)
            mine.folder = f"github-{user_id}"
            mine.jobs, mine.started, mine.opening = {}, [], set()
            self._accounts[user_id] = mine
        mine.github = github
        return mine

    # GitHub, kept small so tests can replace it
    async def login(self) -> str:
        return (await self.github.user())["login"]

    async def _home(self) -> Path:
        return self.root / (self.folder or await self.login())

    async def repos(self) -> list[dict]:
        data = await self.github.api("user/repos?per_page=100&sort=pushed"
                         "&affiliation=owner,collaborator,organization_member")
        return [{"repo": r["full_name"], "private": r["private"], "language": r["language"],
                 "description": r["description"], "pushed_at": r["pushed_at"]} for r in data]

    async def repo_info(self, repo: str) -> dict:
        r = await self.github.api(f"repos/{repo}")
        return {"repo": r["full_name"], "branch": r["default_branch"], "private": r["private"],
                "can_push": bool((r.get("permissions") or {}).get("push")), "size_kb": r["size"]}

    async def create_pull(self, repo: str, branch: str, base: str, title: str, body: str) -> dict:
        r = await self.github.api(f"repos/{repo}/pulls", "POST", {
            "title": title, "head": branch, "base": base, "body": body})
        return {"url": r["html_url"], "number": r["number"]}

    def remote(self, repo: str) -> str:
        return f"https://github.com/{repo}.git"

    def has_key(self) -> bool:
        return self.llm is not llm_mod or bool(os.environ.get("FIREWORKS_API_KEY"))

    # storage
    async def _dir(self, ws_id: str) -> Path:
        owner, sep, name = ws_id.partition("__")
        if not sep or not REPO_RE.match(f"{owner}/{name}") or name in (".", ".."):
            raise WorkspaceError("unknown workspace")
        return await self._home() / ws_id

    async def get(self, ws_id: str) -> dict:
        try:
            ws = json.loads(((await self._dir(ws_id)) / "workspace.json").read_text("utf-8"))
        except (OSError, ValueError):
            raise WorkspaceError("unknown workspace") from None
        return {**ws, "job": self.jobs.get(ws_id), "example": self._is_example(ws["repo"])}

    def _is_example(self, repo: str) -> bool:
        return bool(self.example) and repo.lower() == self.example.lower()

    def _save(self, d: Path, ws: dict) -> None:
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "workspace.json.tmp"
        kept = {k: v for k, v in ws.items() if k not in ("job", "example")}
        tmp.write_text(json.dumps(kept, indent=1), "utf-8")
        tmp.replace(d / "workspace.json")

    async def all(self) -> list[dict]:
        base = await self._home()
        out = [await self.get(p.parent.name) for p in base.glob("*/workspace.json")]
        if self.example and not any(w["example"] for w in out):
            try:
                out.append(await self.add(self.example, trusted=True))  # chosen in .env
            except WorkspaceError:
                pass  # this account can't open it: show the rest without an example
        return sorted(out, key=lambda w: (w["example"], -w["created"]))

    async def add(self, repo: str, trusted: bool) -> dict:
        repo = re.sub(r"^https://github\.com/|(\.git)?/?$", "", repo.strip())
        if not REPO_RE.match(repo):
            raise WorkspaceError("Write the repo as owner/name")
        if not trusted:
            raise WorkspaceError("Confirm that you trust this project first")
        info = await self.repo_info(repo)
        ws_id = info["repo"].replace("/", "__")
        d = await self._dir(ws_id)
        if not (d / "workspace.json").exists():
            if self.folder:
                if len(list((await self._home()).glob("*/workspace.json"))) > HOSTED_WORKSPACES:
                    raise WorkspaceError(f"You can have {HOSTED_WORKSPACES} workspaces at a time")
                if info.get("size_kb", 0) > HOSTED_REPO_KB:
                    raise WorkspaceError("This repo is too large to check here")
            self._save(d, {"id": ws_id, **info, "created": time.time(), "last_checked": None,
                           "result": None, "error": None})
        return await self.get(ws_id)

    async def remove(self, ws_id: str) -> None:
        if ws_id in self.jobs:
            raise WorkspaceError("Wait for the check to finish first")
        if (await self.get(ws_id))["example"]:
            raise WorkspaceError("The example workspace can't be removed")
        d = await self._dir(ws_id)
        if self.sandbox:
            await self.sandbox.remove(self._volume(d))
        await asyncio.to_thread(_rmtree, d)

    # history
    async def history(self, ws_id: str) -> list[dict]:
        """Past checks, newest first, without their diagrams and code."""
        await self.get(ws_id)
        out = []
        for p in sorted((await self._dir(ws_id) / "checks").glob("*.json"), reverse=True):
            try:
                r = json.loads(p.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            tests = r["tests"] and {k: r["tests"][k] for k in ("status", "passed", "failing")}
            out.append({"id": p.stem, **{k: r[k] for k in ("checked_at", "head", "agents", "rejected")},
                        "commits": r["commits"][:1], "tests": tests,
                        "findings": [{k: f.get(k) for k in ("title", "status", "pr")}
                                     for f in r["findings"]]})
        return out

    async def past_check(self, ws_id: str, check_id: str) -> dict:
        if not re.fullmatch(r"\d{1,20}", check_id):
            raise WorkspaceError("unknown check")
        try:
            return json.loads((await self._dir(ws_id) / "checks" / f"{check_id}.json").read_text("utf-8"))
        except (OSError, ValueError):
            raise WorkspaceError("unknown check") from None

    def _remember(self, d: Path, result: dict) -> None:
        folder = d / "checks"
        folder.mkdir(parents=True, exist_ok=True)
        result["id"] = f"{int(result['checked_at'] * 1000):013d}"
        (folder / f"{result['id']}.json").write_text(json.dumps(result), "utf-8")
        for old in sorted(folder.glob("*.json"))[:-MAX_HISTORY]:
            old.unlink()

    # pull requests
    async def open_pull_request(self, ws_id: str, finding_id: str) -> dict:
        """Push the fix to a new branch and open a pull request. Only ever called by a click."""
        ws = await self.get(ws_id)
        if ws["job"]:
            raise WorkspaceError("Wait for the check to finish first")
        result = ws["result"] or {}
        finding = next((f for f in result.get("findings", [])
                        if f.get("id") == finding_id and f.get("edits")), None)
        if finding is None:
            raise WorkspaceError("This fix is no longer part of the last check")
        if finding.get("pr"):
            return ws
        if (ws_id, finding_id) in self.opening:
            raise WorkspaceError("This pull request is already being created")
        self.opening.add((ws_id, finding_id))
        d = await self._dir(ws_id)
        repo, tree = d / "repo", d / f"pr-{uuid.uuid4().hex[:8]}"
        try:
            info = await self.repo_info(ws["repo"])
            if not info.get("can_push"):
                raise WorkspaceError("Your GitHub account can't push to this repo")
            tip = await self._pull(ws, repo)
            if tip != result["head"]:
                raise WorkspaceError("There are newer commits than this check. Check new work first")
            slug = re.sub(r"[^a-z0-9]+", "-", finding["title"].lower()).strip("-")[:40].strip("-")
            branch = f"antibody/{slug or 'fix'}-{finding_id}"
            title, body = pull_request_text(finding)
            user = await self._author()
            await self.github.git("worktree", "add", "-q", "--detach", str(tree.resolve()), tip, cwd=repo)
            await asyncio.to_thread(apply_exact, tree, [Edit(**e) for e in finding["edits"]])
            await self.github.git(
                "-c", f"user.name={user['login']}",
                "-c", f"user.email={user['id']}+{user['login']}@users.noreply.github.com",
                "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}",
                "commit", "-q", "-a", "-m", title, cwd=tree)
            await self.github.git("push", "-q", self.remote(ws["repo"]), f"HEAD:refs/heads/{branch}",
                                  cwd=tree)
            try:
                pr = await self.create_pull(ws["repo"], branch, ws["branch"], title, body)
            except WorkspaceError:
                try:  # leave no stray branch behind
                    await self.github.git("push", "-q", self.remote(ws["repo"]),
                                          f":refs/heads/{branch}", cwd=tree)
                except WorkspaceError:
                    pass
                raise
            finding["pr"] = pr
            self._save(d, ws)
            if (d / "checks" / f"{result.get('id')}.json").exists():
                self._remember(d, result)
            return await self.get(ws_id)
        finally:
            self.opening.discard((ws_id, finding_id))
            await asyncio.to_thread(_rmtree, tree)
            if repo.exists():
                await self.github.git("worktree", "prune", cwd=repo)

    async def _author(self) -> dict:
        return await self.github.user()

    # checking
    async def start(self, ws_id: str, again: bool = False) -> None:
        ws = await self.get(ws_id)
        if ws_id in self.jobs:
            raise WorkspaceError("This project is already being checked")
        if any(o[0] == ws_id for o in self.opening):
            raise WorkspaceError("Wait for the pull request to be created first")
        if self.folder:
            self.started[:] = [t for t in self.started if t > time.time() - 86400]
            if len(self.started) >= HOSTED_CHECKS_PER_DAY:
                raise WorkspaceError(f"You can run {HOSTED_CHECKS_PER_DAY} checks a day")
            self.started.append(time.time())
        self.jobs[ws_id] = {"step": "pull", "detail": "", "started": time.time()}
        task = asyncio.create_task(self._job(ws_id, ws, again))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _job(self, ws_id: str, ws: dict, again: bool) -> None:
        d = await self._dir(ws_id)
        try:
            if self.slots.locked():
                self._step(ws, "pull", "waiting for other checks to finish")
            async with self.slots:
                # Fresh from GitHub: a repo can be renamed, or stop being open to this account.
                ws.update(await self.repo_info(ws["repo"]))
                result = await self.check(ws, d, again)
            if result["head"] != (ws["result"] or {}).get("head") or again or not ws["last_checked"]:
                self._remember(d, result)
            ws["result"], ws["error"] = result, None
            if result["complete"]:
                ws["last_checked"] = result["head"]
        except WorkspaceError as e:
            ws["error"] = str(e)
        except Exception as e:  # noqa: BLE001 - never leave the page waiting
            ws["error"] = f"{type(e).__name__}: {e}"
        finally:
            try:
                self._save(d, ws)
                await asyncio.to_thread(_rmtree, d / "work")
            except OSError:
                pass  # a file still open on Windows; the next check clears it
            self.jobs.pop(ws_id, None)

    def _step(self, ws: dict, step: str, detail: str = "") -> None:
        if ws["id"] in self.jobs:
            self.jobs[ws["id"]].update(step=step, detail=detail)

    def _live(self, ws: dict, **info) -> None:
        if ws["id"] in self.jobs:
            self.jobs[ws["id"]].update(info)

    async def _pull(self, ws: dict, repo: Path) -> str:
        if not (repo / ".git").exists():
            _rmtree(repo)
            repo.parent.mkdir(parents=True, exist_ok=True)
            # symlinks off: a link in the repo must not lead us to files outside it
            await self.github.git("clone", "-q", "--single-branch", "--branch", ws["branch"],
                       "-c", "core.symlinks=false", "-c", "core.autocrlf=false",
                       self.remote(ws["repo"]), str(repo.resolve()), timeout=600.0)
        else:
            await self.github.git("fetch", "-q", "origin", ws["branch"], cwd=repo, timeout=300.0)
            await self.github.git("reset", "-q", "--hard", "FETCH_HEAD", cwd=repo)
        return (await self.github.git("rev-parse", "HEAD", cwd=repo)).strip()

    async def _setup(self, d: Path, repo: Path, files: list[str]) -> tuple[Path, list[str], str]:
        """Give the project its own Python environment. Returns (python, import paths, problem)."""
        venv = d / "venv"
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        near = [f for f in files if len(PurePosixPath(f).parts) <= 2]
        reqs = [f for f in near if re.fullmatch(r"requirements[\w.-]*\.txt", PurePosixPath(f).name)]
        projects = [f for f in near if PurePosixPath(f).name in ("pyproject.toml", "setup.py")]
        paths = [".", "src"]
        for f in reqs + projects:
            folder = str(PurePosixPath(f).parent)
            paths += [p for p in (folder, f"{folder}/src") if p not in paths]
        paths = [p for p in paths if (repo / p).is_dir()]

        wants: list[str] = []
        for f in reqs:
            wants += ["-r", str((repo / f).resolve())]
        for f in projects:
            if not f.endswith(".toml"):
                continue
            try:
                data = tomllib.loads((repo / f).read_text("utf-8"))
            except (tomllib.TOMLDecodeError, UnicodeDecodeError):
                continue
            project = data.get("project", {})
            extras = {**data.get("dependency-groups", {}),
                      **project.get("optional-dependencies", {})}
            wants += project.get("dependencies", [])
            for name in ("dev", "test", "tests", "testing"):
                wants += [x for x in extras.get(name, []) if isinstance(x, str)]
        if not reqs and not projects:
            wants = guess_packages([(repo / f).read_text("utf-8", "replace")
                                    for f in files if _reviewable(f)])
        if self.sandbox:
            lines = [ln for f in reqs for ln in (repo / f).read_text("utf-8", "replace").splitlines()]
            packages, refused = safe_requirements(lines + wants[2 * len(reqs):])
            return await self._setup_sandbox(d, packages, refused, paths)
        stamp = hashlib.sha256(b"\0".join([str(wants).encode()] + [
            (repo / f).read_bytes() for f in reqs + projects])).hexdigest()
        marker = venv / "antibody-stamp"
        if python.exists() and marker.exists() and marker.read_text() == stamp:
            return python, paths, ""

        await asyncio.to_thread(_rmtree, venv)
        uv, env = shutil.which("uv"), _safe_env()
        venv_abs, py_abs = str(venv.resolve()), str(python.resolve())
        if uv:
            make = (uv, "venv", "-q", "--python", sys.executable, venv_abs)
            pip = (uv, "pip", "install", "-q", "--python", py_abs)
        else:
            make = (sys.executable, "-m", "venv", venv_abs)
            pip = (py_abs, "-m", "pip", "install", "-q")
        for cmd in (make, (*pip, "pytest")):
            code, _, err = await _exec(*cmd, env=env, timeout=INSTALL_TIMEOUT)
            if code != 0:
                raise WorkspaceError(f"Could not prepare Python for this project: {err[-300:]}")
        if wants:
            # "--" keeps a dependency line from being read as an option; -r files go before it
            split = 2 * len(reqs)
            cmd = [*pip, *wants[:split]] + (["--", *wants[split:]] if wants[split:] else [])
            code, _, err = await _exec(*cmd, cwd=repo, env=env, timeout=INSTALL_TIMEOUT)
            if code != 0:
                return python, paths, err.strip()[-500:]  # no marker: try again next time
        marker.write_text(stamp)
        return python, paths, ""

    def _volume(self, d: Path) -> str:
        return f"antibody-{hashlib.sha256(str(d.resolve()).encode()).hexdigest()[:24]}"

    async def _setup_sandbox(self, d: Path, packages: list[str], refused: list[str],
                             paths: list[str]) -> tuple[Path, list[str], str]:
        volume, marker = self._volume(d), d / "sandbox-stamp"
        problem = f"not installed, for safety: {', '.join(refused)[:300]}" if refused else ""
        stamp = json.dumps(sorted(packages))
        if not (marker.exists() and marker.read_text("utf-8") == stamp
                and await self.sandbox.has(volume)):
            marker.unlink(missing_ok=True)
            failed = await self.sandbox.install(volume, packages, INSTALL_TIMEOUT)
            if failed:
                return Path(volume), paths, failed
            marker.write_text(stamp, "utf-8")
        return Path(volume), paths, problem

    async def _pytest(self, python: Path, root: Path, paths: list[str],
                      target: str | None = None) -> dict:
        if not self.sandbox:
            return await run_pytest(python, root, paths, target)
        report, output, timed_out = await self.sandbox.pytest(str(python), root, paths, target,
                                                              TEST_TIMEOUT)
        cases = None
        if report and not timed_out:
            try:
                cases = _read_junit(report)
            except ET.ParseError:
                pass
        return {"cases": cases, "output": output, "timed_out": timed_out}

    async def _changed(self, repo: Path, base: str | None, head: str, tracked: list[str]
                       ) -> tuple[list[str], str]:
        """Python files to review and their diff. Without a base: all, newest work first."""
        if base:
            out = await self.github.git("diff", "--name-only", "-z", "--diff-filter=d", base, head, cwd=repo)
            files = [f for f in out.split("\0") if f in tracked]
            diff = await self.github.git("diff", base, head, "--", *files, cwd=repo) if files else ""
            return files, diff[:SOURCE_BUDGET // 3]
        recent = await self.github.git("log", "-n", "200", "--name-only", "-z", "--format=", cwd=repo)
        order = {f: i for i, f in reversed(list(enumerate(
            x.strip("\n") for x in recent.split("\0"))))}
        return sorted(tracked, key=lambda f: (is_test_file(f), order.get(f, 10**6), f)), ""

    async def check(self, ws: dict, d: Path, again: bool = False) -> dict:
        t0 = time.time()
        repo, work = d / "repo", d / "work"
        self._step(ws, "pull")
        if self.sandbox:
            await self.sandbox.ready()
        head = await self._pull(ws, repo)
        previous = ws.get("result") or {}
        base = ws["last_checked"]
        if base and base == head and again:
            base = previous.get("base")  # look at the same commits once more
        if base:
            try:
                await self.github.git("cat-file", "-e", f"{base}^{{commit}}", cwd=repo)
            except WorkspaceError:
                base = None  # history was rewritten
        result = {"base": base, "head": head, "checked_at": t0, "commits": [], "files": [],
                  "skipped": [], "tests": None, "setup_problem": "", "findings": [],
                  "rejected": 0, "agents": None, "complete": True, "message": "", "map": None}

        files: list[str] = []

        def done(message: str = "") -> dict:
            # Agents miss things, so a bug found earlier stays until its file changes.
            same_code = previous.get("head") == head
            new = [(f["path"], f["line"]) for f in result["findings"]]
            result["findings"] += [
                {**f, "earlier": True} for f in previous.get("findings", [])
                if (same_code or (base and f["path"] in tracked and f["path"] not in files))
                and not any(p == f["path"] and abs(line - f["line"]) <= 3 for p, line in new)]
            result.update(message=message, seconds=round(time.time() - t0, 1))
            return result

        all_files = [f for f in (await self.github.git("ls-files", "-z", cwd=repo)).split("\0") if f]
        tracked = [f for f in all_files if _reviewable(f)]

        def read(f: str) -> str | None:
            try:
                return (repo / f).read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                return None

        if tracked:
            code = {f: s for f in tracked if not is_test_file(f) and (s := read(f)) is not None}
            result["map"] = await asyncio.to_thread(build_map, code)

        if base == head:
            # Nothing new: keep showing what the last check found.
            return {**(previous or result), "checked_at": t0, "complete": True,
                    "map": result["map"],
                    "message": "No new commits since the last check."}
        log = await self.github.git("log", "-n", "10", "--format=%h%x1f%s%x1f%an",
                         f"{base}..{head}" if base else head, cwd=repo)
        result["commits"] = [dict(zip(("sha", "subject", "author"), ln.split("\x1f")))
                             for ln in log.splitlines()]
        if not tracked:
            return done("This project has no Python files. Workspaces only check Python for now.")
        files, diff = await self._changed(repo, base, head, tracked)
        if not files:
            return done("The new commits don't change any Python files.")

        batches, result["skipped"] = split_files({f: read(f) for f in files}, self.n)
        sources = {f: s for b in batches for f, s in b.items()}
        result["files"] = list(sources)
        # Other files help as context, when everything to review fits in one batch.
        context: dict[str, str] = {}
        if len(batches) == 1:
            others = {f: read(f) for f in tracked if f not in files and not is_test_file(f)}
            room = SOURCE_BUDGET - sum(map(len, sources.values()))
            context = (split_files(others, 1, room)[0] or [{}])[0]
            sources.update(context)

        # The page draws this while the check is still running.
        self._live(ws, map=result["map"], reviewing=result["files"], new_only=bool(base))
        self._step(ws, "setup")
        python, paths, result["setup_problem"] = await self._setup(d, repo, all_files)

        self._step(ws, "tests")
        await asyncio.to_thread(_rmtree, work)

        async def make_copy(name: str) -> Path:
            await asyncio.to_thread(shutil.copytree, repo, work / name,
                                    ignore=shutil.ignore_patterns(".git"))
            return work / name

        run = await self._pytest(python, await make_copy("original"), paths)
        base_cases = run["cases"]
        result["tests"] = summarize_tests(run)

        if not self.has_key():
            result["complete"] = False
            return done("The agents need FIREWORKS_API_KEY in .env, so only the project's own "
                        "tests ran.")
        if not any(not is_test_file(f) for f in sources) or not batches:
            return done("Only test files changed, so there was nothing to review.")

        self._step(ws, "agents", f"0 of {self.n} agents finished")
        system = PROMPT_PATH.read_text(encoding="utf-8")
        findings: list[dict] = []
        errors: list[str] = []
        finished = 0

        async def agent(i: int) -> None:
            nonlocal finished
            user = build_prompt(batches[i % len(batches)], context, diff, result["tests"],
                                FOCUS[i % len(FOCUS)])
            try:
                text, _, _ = await self.llm.complete(self.model, system, user,
                                                     timeout=AGENT_TIMEOUT)
                findings.extend({**f, "agent": i} for f in parse_findings(text))
            except Exception as e:  # noqa: BLE001 - timeout, 429, network, bad reply
                kind = "" if type(e) is ValueError else f"{type(e).__name__}: "
                errors.append(f"{kind}{str(e)[:200]}")
            finished += 1
            self._step(ws, "agents", f"{finished} of {self.n} agents finished")

        await asyncio.gather(*(agent(i) for i in range(self.n)))
        result["agents"] = {"asked": self.n, "failed": len(errors),
                            "error": errors[0] if errors else ""}
        if len(errors) == self.n:
            result["complete"] = False
            return done("None of the agents could answer, so the code was not reviewed.")

        groups, result["rejected"] = group_findings(findings, sources)
        self._step(ws, "verify", f"testing {len(groups[:MAX_GROUPS])} possible fixes")
        self._live(ws, suspects=[{k: g[0][k] for k in ("title", "path", "line")}
                                 for g in groups[:MAX_GROUPS]])
        slots = asyncio.Semaphore(3)

        async def try_fix(f: dict) -> dict:
            name = f"fix-{uuid.uuid4().hex[:8]}"
            root = await make_copy(name)
            try:
                f["diff"] = apply_edits(root, f["edits"], allowed_prefix="")
                for p in {e.path for e in f["edits"]}:
                    ast.parse((root / p).read_text(encoding="utf-8"))
            except (EditError, SyntaxError, ValueError):
                return {**f, "status": "rejected"}
            if not f["diff"]:
                return {**f, "status": "rejected"}
            before = after = None
            if f["test"].strip():
                test_name = f"test_antibody_{name[4:]}.py"
                original = await make_copy(f"{name}-before")
                for r in (original, root):
                    (r / test_name).write_text(f["test"], encoding="utf-8")
                before = _single(await self._pytest(python, original, paths, test_name))
                after = _single(await self._pytest(python, root, paths, test_name))
                (root / test_name).unlink()
            fixed = (await self._pytest(python, root, paths))["cases"] if base_cases else None
            status, proof = judge(before, after, base_cases, fixed)
            return {**f, "status": status, "proof": proof}

        async def settle(group: list[dict]) -> dict | None:
            """The first fix a test backs, else the first that does no harm."""
            fallback = None
            async with slots:
                for f in group[:MAX_TRIES]:
                    res = await try_fix(f)
                    if res["status"] in ("proven", "tested"):
                        fallback = res
                        break
                    if res["status"] == "suggested" and fallback is None:
                        fallback = res
            if fallback is None:
                return None
            return {"id": uuid.uuid4().hex[:8], "edits": [e.to_dict() for e in fallback["edits"]],
                    **{k: fallback[k] for k in ("title", "why", "severity", "path", "line", "diff",
                                                "test", "status", "proof")},
                    "votes": len({f["agent"] for f in group})}

        settled = await asyncio.gather(*(settle(g) for g in groups[:MAX_GROUPS]))
        kept = [s for s in settled if s]
        result["rejected"] += len(settled) - len(kept)
        result["findings"] = sorted(kept, key=lambda s: ("proven", "tested", "suggested").index(s["status"]))
        return done()
