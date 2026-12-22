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

from antibody import settings
from antibody import llm as llm_mod
from antibody.edits import EditError, apply_edits
from antibody.family import run_family
from antibody.files import (SKIP_DIRS, ext, fence, is_code, is_js, is_test_file, rank, readable,
                            reviewable)
from antibody.github import GitHub, WorkspaceError
from antibody.github import run as _exec
from antibody.js_tests import (LABEL, JsPackage, command, find_packages, finish,
                               install_here, link_packages, package_of, runner_for, stage, stamp,
                               test_env, test_here, test_path, uses_node_test)
from antibody.project_map import build_map
from antibody.runner import ENV_ALLOWLIST
from antibody.sandbox import NODE_IMAGE, Sandbox, safe_requirements
from antibody.types import Edit

ROOT = Path("runs/workspaces")
PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "review.md"
SECOND_PATH = PROMPT_PATH.with_name("double_check.md")
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+$")
# Installed when a project imports them but lists no dependencies. Only names whose package is
# called the same, so a typo in someone's import can never install an unknown package.
WELL_KNOWN = {"fastapi", "flask", "django", "starlette", "pydantic", "requests", "httpx",
              "sqlalchemy", "numpy", "pandas", "click", "jinja2"}
SOURCE_BUDGET = settings.MAX_FILE_SIZE  # largest file an agent reads, in characters
PART_BUDGETS = (settings.PART_SIZE, 2 * settings.PART_SIZE, SOURCE_BUDGET)
# small parts are answered sooner and read better
MAX_PARTS = settings.MAX_PARTS
CONTEXT_BUDGET = 2 * settings.PART_SIZE
PART_CONTEXT = settings.PART_SIZE // 2  # code that a part of a larger project uses
TEST_TIMEOUT = settings.TEST_S
INSTALL_TIMEOUT = settings.INSTALL_S
EXPLAIN_TIMEOUT = 12.0
AGENT_TRIES = settings.AGENT_TRIES  # a try that goes wrong is dropped after a few seconds
MAX_TRIES = settings.FIXES_PER_BUG  # fixes tried per bug
MAX_COMMITS = settings.MAX_COMMITS
MAX_HISTORY = settings.CHECKS_KEPT  # checks kept per workspace
SCOPE = 2  # raised when checks learn to read more, so projects get one full check again
NO_TESTS = "Antibody can't run tests for this kind of file, so read the fix before using it"
# Limits for a hosted Antibody, where strangers share one machine and one AI bill.
HOSTED_WORKSPACES = settings.ACCOUNT_WORKSPACES
HOSTED_CHECKS_PER_DAY = settings.ACCOUNT_CHECKS
HOSTED_REPO_KB = settings.ACCOUNT_REPO_MB * 1000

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


def guess_packages(sources: list[str]) -> list[str]:
    """Well-known packages that these files import."""
    found = {m for s in sources
             for m in re.findall(r"^\s*(?:from|import)\s+(\w+)", s, re.MULTILINE)} & WELL_KNOWN
    if found & {"fastapi", "starlette"}:
        found.add("httpx")  # their test client needs it
    return sorted(found)


# ---- agents


# Short names of FOCUS, in the same order, for the live view of a check
FOCUS_NAMES = ["meaning", "boundaries", "missing values", "arithmetic", "error handling", "callers",
               "user input", "shared state"]
TEST_FOCUS = "The project's own tests fail. Find the bug in the code that makes them fail."


def split_files(files: dict[str, str | None], most: int, budget: int = SOURCE_BUDGET,
                largest: int = 0) -> tuple[list[dict[str, str]], list[str]]:
    """Pack files into at most `most` batches of `budget` characters. Returns (batches, left out).

    A file over the budget, but not over `largest`, gets a batch of its own."""
    batches: list[dict[str, str]] = []
    left_out = []
    for path, text in files.items():
        if text is None or len(text) > max(budget, largest):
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


def parse_verdict(text: str) -> dict:
    """{"real": bool, "reason": str} from a second agent; {} if the reply has none."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"{", text):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("real"), bool):
            return obj
    return {}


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


def find_file(finding: dict, sources: dict[str, str]) -> dict:
    """An agent sometimes names the wrong file. If the text it changes is in exactly one other
    file, that is the file it meant."""
    edits = []
    for e in finding["edits"]:
        if e.path not in sources or sources[e.path].count(e.old) != 1:
            hits = [p for p, s in sources.items() if not is_test_file(p) and s.count(e.old) == 1]
            if len(hits) == 1 and e.old.strip():
                e = Edit(hits[0], e.old, e.new)
        edits.append(e)
    return {**finding, "edits": edits}


def near_files(finding: dict, sources: dict[str, str]) -> dict[str, str]:
    """Files that may be the one an inexact edit meant: the named file, files with the same name,
    and files holding its first changed line."""
    out = {}
    for e in finding["edits"]:
        stem = PurePosixPath(e.path).stem.split(".")[0]
        line = next((ln.strip() for ln in e.old.splitlines() if len(ln.strip()) > 8), "")
        for p, s in sources.items():
            if not is_test_file(p) and (p == e.path or PurePosixPath(p).stem.split(".")[0] == stem
                                        or (line and line in s)):
                out[p] = s
    return dict(list(out.items())[:3])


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


def build_prompt(primary: dict[str, str], context: dict[str, str], diff: str, tests: dict | None,
                 focus: str, test_with: dict[str, str] | None = None) -> str:
    parts = [f"Focus hint: {focus}"]
    if diff:
        parts.append(f"\n## What changed since the last check\n```diff\n{diff}\n```")
    if tests and tests["failing"]:
        parts.append("\n## Failing tests\n" + "\n".join(tests["failing"][:20])
                     + "\n" + tests["output"])
    for title, files in (("Files to review", primary), ("Other project files (context)", context)):
        if files:
            parts.append(f"\n## {title}")
            for p, src in files.items():
                hint = (test_with or {}).get(p)
                parts.append(f"### {p}{f' ({hint})' if hint else ''}\n```{fence(p)}\n{src}\n```")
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


def has_pytest_settings(root: Path) -> bool:
    for name, mark in (("pytest.ini", ""), (".pytest.ini", ""), ("pyproject.toml", "[tool.pytest"),
                       ("tox.ini", "[pytest]"), ("setup.cfg", "[tool:pytest]")):
        f = root / name
        if f.is_file() and mark in f.read_text("utf-8", "replace"):
            return True
    return False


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
    if not has_pytest_settings(root):
        # Else pytest looks in the folders above, finds Antibody's own settings, and names each
        # test after the folder of this copy, so the copies could not be compared.
        (scratch / "pytest.ini").write_text("[pytest]\n", "utf-8")
        args += ["-c", str((scratch / "pytest.ini").resolve()), f"--rootdir={root.resolve()}"]
    if target:
        args.append(target)
    with open(log, "wb") as f:  # a file, so a child process left behind cannot block us
        timed_out = await run_family(*args, cwd=str(root), env=env, stdout=f, stderr=f,
                                     timeout=TEST_TIMEOUT)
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
            "not_run": run.get("not_run", []),
            "output": run["output"] if status in ("failed", "error") or run.get("not_run") else ""}


def merge_runs(runs: list[tuple[str, dict]]) -> dict:
    """The runs of several test tools as one, naming the tools that could not run."""
    if not runs:
        return {"cases": {}, "output": "", "timed_out": False, "not_run": []}
    ran = [r["cases"] for _, r in runs if r["cases"] is not None]
    cases = {k: v for c in ran for k, v in c.items()} if ran else None
    loud = [f"{name}:\n{r['output']}" if len(runs) > 1 else r["output"] for name, r in runs
            if r["cases"] is None or any(v in ("fail", "error") for v in r["cases"].values())]
    return {"cases": cases, "output": "\n\n".join(loud),
            "timed_out": cases is None and any(r["timed_out"] for _, r in runs),
            "not_run": [name for name, r in runs if r["cases"] is None] if ran else []}


def _single(run: dict) -> str:
    states = set((run["cases"] or {}).values())
    if "fail" in states:
        return "fail"
    return "pass" if states == {"pass"} else "error"


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except ValueError:
        return False  # settings files often have comments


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
        lang = "python" if finding["path"].endswith(".py") else "ts"
        fence = "`" * max(3, 1 + max(map(len, re.findall("`+", finding["test"])), default=0))
        parts.append("<details><summary>The test the agent wrote</summary>\n\n"
                     f"{fence}{lang}\n{finding['test'].strip()}\n{fence}\n\n</details>")
    parts.append("Found by Antibody. Please review it before merging.")
    return f"Fix: {title}", "\n\n".join(p for p in parts if p)


def pull_request_text_for_all(findings: list[dict]) -> tuple[str, str]:
    parts = [f"This pull request carries {len(findings)} fixes. Antibody tested each one, and the "
             "project's tests ran with them applied."]
    for f in findings:
        title, body = pull_request_text(f)
        parts.append(f"## {title}\n\n" + body.rsplit("\n\nFound by Antibody", 1)[0])
    parts.append("Found by Antibody. Please review it before merging.")
    return f"Fix {len(findings)} bugs found by Antibody", "\n\n".join(parts)


def commit_comment(result: dict, link: str = "") -> str:
    """What Antibody posts under a commit it checked by itself."""
    found = [f for f in result["findings"] if not f.get("earlier")]
    if not found:
        text = "**Antibody checked this push and found no bugs.**"
    else:
        lines = [f"**Antibody checked this push and found {len(found)} possible "
                 f"bug{'s' * (len(found) > 1)}.**", ""]
        for f in found:
            word = {"proven": "fix proven", "tested": "fix tested"}.get(f["status"], "suggestion")
            lines.append(f"- {' '.join(_quiet(f['title']).split())} (`{f['path']}`, line "
                         f"{f['line']}, {word})")
        text = "\n".join(lines)
    if link:
        text += f"\n\n[See the fixes and open pull requests]({link})"
    return text


class Workspaces:
    """One account's workspaces. for_account() gives others the same settings and limits."""

    def __init__(self, model: str, n: int, llm=llm_mod, root: Path = ROOT, example: str = "",
                 github: GitHub | None = None, sandbox: Sandbox | None = None):
        self.model, self.n, self.llm, self.root = model, n, llm, Path(root)
        self.example = example  # a repo every account gets as a ready-made workspace
        self.github = github or GitHub()
        self.sandbox = sandbox
        self.folder = ""  # set for a hosted account
        self.hosted = False  # visitors sign in with GitHub
        self.link = ""  # this Antibody's address, for links posted on GitHub
        self.jobs: dict[str, dict] = {}  # workspace id -> progress of the running check
        self.started: list[float] = []  # when this account started its recent checks
        self.opening: set[tuple[str, str]] = set()  # pull requests being created
        self.tasks: set[asyncio.Task] = set()
        self.slots = asyncio.Semaphore(2)  # checks at once, shared by all accounts
        # Test runs at once, also shared: more only makes each of them slower.
        self.runs = asyncio.Semaphore(settings.TESTS_AT_ONCE)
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
        return self.llm is not llm_mod or llm_mod.ready()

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

    def public_example(self) -> dict | None:
        """The latest check of the example repo by any account, for visitors who are not signed in.

        Only for a repo that is public on GitHub, and without anything about who checked it."""
        found = []
        name = self.example.replace("/", "__")
        for p in self.root.glob("*/*/workspace.json") if self.example else ():
            if p.parent.name.lower() != name.lower():
                continue
            try:
                ws = json.loads(p.read_text("utf-8"))
            except (OSError, ValueError):
                continue
            if ws.get("private") is False and (ws.get("result") or {}).get("agents"):
                found.append(ws)
        if not found:
            return None
        best = max(found, key=lambda w: (w["result"]["complete"], w["result"]["checked_at"]))
        return {**{k: best[k] for k in ("id", "repo", "branch", "result")}, "example": True}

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

    async def configure(self, ws_id: str, watch: bool | None = None,
                        comment: bool | None = None) -> dict:
        """watch: check new pushes by itself. comment: post what it found under the commit."""
        ws = await self.get(ws_id)
        if watch is not None:
            ws["watch"] = watch
        if comment is not None:
            ws["comment"] = comment
        self._save(await self._dir(ws_id), ws)
        return await self.get(ws_id)

    def accounts(self) -> list["Workspaces"]:
        """Everyone whose workspaces can be watched now: this PC, or the signed-in visitors."""
        return list(self._accounts.values()) if self.hosted else [self]

    async def look_for_pushes(self) -> list[str]:
        """Start a check of new work for every watched workspace that has new commits."""
        started = []
        for mine in self.accounts():
            try:
                spaces = await mine.all()
            except WorkspaceError:
                continue  # signed out, or GitHub is not answering
            for ws in spaces:
                if not ws.get("watch") or ws["job"]:
                    continue
                try:
                    out = await mine.github.git("ls-remote", mine.remote(ws["repo"]),
                                                f"refs/heads/{ws['branch']}", timeout=60.0)
                    head = out.split()[0] if out.split() else ""
                    if head and head != (ws["result"] or {}).get("head"):
                        await mine.start(ws["id"], auto=True)
                        started.append(ws["id"])
                except WorkspaceError:
                    continue
        return started

    async def watch_forever(self) -> None:
        while True:
            await asyncio.sleep(settings.WATCH_MINUTES * 60)
            try:
                await self.look_for_pushes()
            except Exception:  # noqa: BLE001 - one bad round must not end the watching
                pass

    async def post_comment(self, ws: dict, result: dict) -> str:
        r = await self.github.api(f"repos/{ws['repo']}/commits/{result['head']}/comments", "POST",
                                  {"body": commit_comment(result, self.link)})
        return r.get("html_url", "")

    async def remove(self, ws_id: str) -> None:
        if ws_id in self.jobs:
            raise WorkspaceError("Wait for the check to finish first")
        if (await self.get(ws_id))["example"]:
            raise WorkspaceError("The example workspace can't be removed")
        d = await self._dir(ws_id)
        if self.sandbox:
            await self.sandbox.remove(self._volume(d))
            await self.sandbox.remove(f"{self._volume(d)}-js")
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
    async def open_pull_request(self, ws_id: str, finding_id: str | None = None) -> dict:
        """Push fixes to a new branch and open a pull request. Only ever called by a click.

        Without finding_id: one pull request with every tested fix that has none yet."""
        ws = await self.get(ws_id)
        if ws["job"]:
            raise WorkspaceError("Wait for the check to finish first")
        result = ws["result"] or {}
        usable = [f for f in result.get("findings", []) if f.get("id") and f.get("edits")]
        if finding_id:
            chosen = [f for f in usable if f["id"] == finding_id]
            if not chosen:
                raise WorkspaceError("This fix is no longer part of the last check")
            if chosen[0].get("pr"):
                return ws
        else:
            chosen = [f for f in usable if not f.get("pr") and not f.get("earlier")
                      and f["status"] in ("proven", "tested")]
            if len(chosen) < 2:
                raise WorkspaceError("There are not two tested fixes without a pull request")
        finding_id = finding_id or "all"
        if (ws_id, finding_id) in self.opening or any(o[0] == ws_id for o in self.opening):
            raise WorkspaceError("A pull request is already being created")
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
            if len(chosen) == 1:
                slug = re.sub(r"[^a-z0-9]+", "-", chosen[0]["title"].lower()).strip("-")[:40].strip("-")
                branch = f"antibody/{slug or 'fix'}-{finding_id}"
                title, body = pull_request_text(chosen[0])
            else:
                branch = f"antibody/fix-{len(chosen)}-bugs-{uuid.uuid4().hex[:8]}"
                title, body = pull_request_text_for_all(chosen)
            user = await self._author()
            await self.github.git("worktree", "add", "-q", "--detach", str(tree.resolve()), tip, cwd=repo)
            for f in chosen:
                try:
                    await asyncio.to_thread(apply_exact, tree, [Edit(**e) for e in f["edits"]])
                except WorkspaceError:
                    if len(chosen) == 1:
                        raise
                    raise WorkspaceError("Two of these fixes change the same lines. Open them one at "
                                         "a time instead") from None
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
            for f in chosen:
                f["pr"] = pr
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
    async def start(self, ws_id: str, again: bool = False, commits: int | None = None,
                    whole: bool = False, auto: bool = False) -> None:
        """commits: read only what the last few commits changed. whole: read the entire repo."""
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
        self.jobs[ws_id] = {"steps": {}, "started": time.time(), "auto": auto}
        task = asyncio.create_task(self._job(ws_id, ws, again, commits, whole, auto))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _job(self, ws_id: str, ws: dict, again: bool, commits: int | None,
                   whole: bool, auto: bool = False) -> None:
        d = await self._dir(ws_id)
        try:
            if self.slots.locked():
                self._step(ws, "pull", "waiting for other checks to finish")
            async with self.slots:
                # Fresh from GitHub: a repo can be renamed, or stop being open to this account.
                ws.update(await self.repo_info(ws["repo"]))
                result = await self.check(ws, d, again, commits, whole)
            if result["head"] != (ws["result"] or {}).get("head") or again or commits or whole or not ws["last_checked"]:
                self._remember(d, result)
            ws["result"], ws["error"] = result, None
            if result["complete"] and not result.get("partial"):
                ws["last_checked"] = result["head"]
            if auto and ws.get("comment") and result["agents"]:
                try:
                    result["comment"] = await self.post_comment(ws, result)
                except WorkspaceError as e:
                    result["comment_error"] = str(e)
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

    def _step(self, ws: dict, step: str, detail: str = "", done: bool = False) -> None:
        """Several steps can be running at the same time."""
        if ws["id"] in self.jobs:
            self.jobs[ws["id"]]["steps"][step] = {"detail": detail, "done": done}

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
                                    for f in files if f.endswith(".py") and reviewable(f)])
        if self.sandbox:
            lines = [ln for f in reqs for ln in (repo / f).read_text("utf-8", "replace").splitlines()]
            packages, refused = safe_requirements(lines + wants[2 * len(reqs):])
            await self.sandbox.ready()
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
        async with self.runs:
            if not self.sandbox:
                return await run_pytest(python, root, paths, target)
            report, output, timed_out = await self.sandbox.pytest(
                str(python), root, paths, target, TEST_TIMEOUT)
        cases = None
        if report and not timed_out:
            try:
                cases = _read_junit(report)
            except ET.ParseError:
                pass
        return {"cases": cases, "output": output, "timed_out": timed_out}

    async def _setup_js(self, d: Path, packages: list[JsPackage]) -> str:
        """Install npm packages once per set of versions. Returns the problem, or ""."""
        refused = [x for p in packages for x in p.refused]
        notes = [f"not installed, for safety: {', '.join(refused)[:300]}"] if refused else []
        folder, marker, want = d / "node", d / "node-stamp", stamp(packages)
        volume = f"{self._volume(d)}-js"
        if self.sandbox:
            await self.sandbox.ready(NODE_IMAGE)
        if not (marker.exists() and marker.read_text("utf-8") == want
                and (await self.sandbox.has(volume) if self.sandbox else folder.is_dir())):
            marker.unlink(missing_ok=True)
            await asyncio.to_thread(_rmtree, folder)
            folder.mkdir(parents=True)
            if self.sandbox:
                failed = ""
                if stage(packages, folder):
                    failed = await self.sandbox.install_node(volume, folder, INSTALL_TIMEOUT)
                else:
                    await _exec("docker", "volume", "create", volume, timeout=60.0)
            else:
                failed = await install_here(packages, folder, _safe_env(), INSTALL_TIMEOUT)
            if failed:
                notes.append(failed)
            else:
                marker.write_text(want, "utf-8")
        return "; ".join(notes)

    async def _js_test(self, d: Path, root: Path, packages: list[JsPackage], package: JsPackage,
                       runner: str, targets: list[str] = (), alone: bool = False) -> dict:
        """alone: nothing else is running, so the tool may use more of the processor."""
        targets = [package.relative(t) for t in targets]
        place = "/work" if package.root == "." else f"/work/{package.root}"
        async with self.runs:
            if not self.sandbox:
                return await test_here(root, package, runner, targets, TEST_TIMEOUT,
                                       max(2, (os.cpu_count() or 4) // 2) if alone else 2)
            report, output, timed_out = await self.sandbox.node_tests(
                f"{self._volume(d)}-js", root, package.root,
                [f"{i}={p.root}" for i, p in enumerate(packages)],
                command(runner, "/tmp/report", package.node_tests, targets), test_env(2), TEST_TIMEOUT)
        return finish(report, output, timed_out, runner, [place, "/work"])

    async def _changed(self, repo: Path, base: str | None, head: str, tracked: list[str]
                       ) -> tuple[list[str], str]:
        """Files to review and their diff. Without a base: all, newest work first."""
        if base:
            out = await self.github.git("diff", "--name-only", "-z", "--diff-filter=d", base, head, cwd=repo)
            files = [f for f in out.split("\0") if f in tracked]
            diff = await self.github.git("diff", base, head, "--", *files, cwd=repo) if files else ""
            return files, diff[:SOURCE_BUDGET // 3]
        recent = await self.github.git("log", "-n", "200", "--name-only", "-z", "--format=", cwd=repo)
        order = {f: i for i, f in reversed(list(enumerate(
            x.strip("\n") for x in recent.split("\0"))))}
        return sorted(tracked, key=lambda f: (rank(f), is_test_file(f), order.get(f, 10**6), f)), ""

    async def _holds(self, repo: Path, *args: str) -> bool:
        try:
            await self.github.git(*args, cwd=repo)
            return True
        except WorkspaceError:
            return False

    async def check(self, ws: dict, d: Path, again: bool = False, commits: int | None = None,
                    whole: bool = False) -> dict:
        t0 = time.time()
        repo, work = d / "repo", d / "work"
        self._step(ws, "pull")
        head = await self._pull(ws, repo)
        previous = ws.get("result") or {}
        # A check from before all file types were read says nothing about most of the project.
        base = ws["last_checked"] if previous.get("scope") == SCOPE and not whole else None
        if base and base == head and again:
            base = previous.get("base")  # look at the same commits once more
        if base and not await self._holds(repo, "cat-file", "-e", f"{base}^{{commit}}"):
            base = None  # history was rewritten
        partial, moved = False, set()
        if commits:
            checked = base
            line = (await self.github.git("rev-list", "--first-parent", "-n", str(commits + 1), head,
                                          cwd=repo)).split()
            base = line[commits] if len(line) > commits else None  # fewer commits: the whole project
            # Older work nobody has read yet must still be read by the next normal check.
            partial = bool(base) and not (checked and await self._holds(
                repo, "merge-base", "--is-ancestor", base, checked))
            if (before := previous.get("head")) and await self._holds(
                    repo, "cat-file", "-e", f"{before}^{{commit}}"):
                moved = set((await self.github.git("diff", "--name-only", "-z", before, head,
                                                   cwd=repo)).split("\0"))
        result = {"base": base, "head": head, "checked_at": t0, "commits": [], "files": [],
                  "skipped": [], "tests": None, "setup_problem": "", "findings": [],
                  "rejected": 0, "agents": None, "complete": True, "message": "", "map": None,
                  "scope": SCOPE, "untested": "",
                  "partial": partial, "last_commits": commits if base and commits else None}

        files: list[str] = []

        def done(message: str = "") -> dict:
            # Agents miss things, so a bug found earlier stays until its file changes.
            same_code = previous.get("head") == head
            new = [(f["path"], f["line"]) for f in result["findings"]]
            result["findings"] += [
                {**f, "earlier": True} for f in previous.get("findings", [])
                if not (f.get("untested") and result["complete"]) and (same_code or (base and f["path"] in tracked
                                      and f["path"] not in files and f["path"] not in moved))
                and not any(p == f["path"] and abs(line - f["line"]) <= 3 for p, line in new)]
            result.update(message=message, seconds=round(time.time() - t0, 1))
            return result

        all_files = [f for f in (await self.github.git("ls-files", "-z", cwd=repo)).split("\0") if f]

        def load() -> dict[str, str]:
            found = {}
            for f in all_files:
                path = repo / f
                if reviewable(f) and path.is_file() and path.stat().st_size < 2_000_000:
                    if (text := readable(path.read_bytes())) is not None:
                        found[f] = text
            return found

        texts = await asyncio.to_thread(load)
        read = texts.get
        tracked = list(texts)
        if tracked:
            code = {f: s for f, s in texts.items() if is_code(f) and not is_test_file(f)}
            result["map"] = await asyncio.to_thread(build_map, code)

        if base == head and not commits:
            # Nothing new: keep showing what the last check found.
            return {**(previous or result), "checked_at": t0, "complete": True,
                    "map": result["map"],
                    "message": "No new commits since the last check."}
        log = await self.github.git("log", "-n", str(max(10, commits or 0)), "--format=%h%x1f%s%x1f%an",
                         f"{base}..{head}" if base else head, cwd=repo)
        result["commits"] = [dict(zip(("sha", "subject", "author"), ln.split("\x1f")))
                             for ln in log.splitlines()]
        if not tracked:
            return done("This project has no files that can be read as text.")
        files, diff = await self._changed(repo, base, head, tracked)
        if not files:
            return done("The new commits don't change any files that can be reviewed.")

        to_read = files if base or all(map(is_test_file, files)) else [
            f for f in files if not is_test_file(f)]  # fixes never change tests
        for budget in PART_BUDGETS:
            batches, result["skipped"] = split_files({f: read(f) for f in to_read}, MAX_PARTS,
                                                     budget, SOURCE_BUDGET)
            if all(len(read(f)) > SOURCE_BUDGET for f in result["skipped"]):
                break
        if not base:  # code we could not read, such as generated files squeezed onto long lines
            result["skipped"] += [f for f in all_files if f not in texts and is_code(f) and reviewable(f)]
        sources = {f: s for b in batches for f, s in b.items()}
        result["files"] = list(sources)
        # Other files help as context: all that fit, or the code that each part uses.
        contexts: list[dict[str, str]] = [{} for _ in batches]
        if len(batches) == 1:
            others = {f: read(f) for f in sorted(tracked, key=is_test_file) if f not in batches[0]}
            contexts = split_files(others, 1, CONTEXT_BUDGET)[0] or [{}]
            sources.update(contexts[0])
        else:
            for b, context in zip(batches, contexts):
                used = {to: read(to) for start, to in result["map"]["edges"]
                        if start in b and to not in b and to in texts}
                context.update((split_files(used, 1, PART_CONTEXT)[0] or [{}])[0])
                sources.update(context)

        # The page draws this while the check is still running.
        self._live(ws, map=result["map"], reviewing=result["files"], new_only=bool(base))
        self._step(ws, "pull", done=True)
        tests = {f: s for f, s in texts.items() if is_test_file(f)}
        packages = find_packages(repo, all_files, tests) if any(is_js(f) for f in tracked) else []
        python, paths = Path(sys.executable), ["."]
        # Every test tool the project has: (name to show, "py" or "js", how to run it)
        suites: list[tuple] = []
        base_runs: list[dict] = []
        broken: dict[str, str] = {}  # "py" or "js" -> why its tests can't run here

        async def make_copy(name: str) -> Path:
            await asyncio.to_thread(shutil.copytree, repo, work / name,
                                    ignore=shutil.ignore_patterns(".git", "node_modules"))
            if packages and not self.sandbox:
                await asyncio.to_thread(link_packages, work / name, packages, d / "node")
            return work / name

        async def set_up(kind: str) -> str:
            nonlocal python, paths
            try:
                if kind == "js":
                    return await self._setup_js(d, packages)
                python, paths, problem = await self._setup(d, repo, all_files)
                return problem
            except WorkspaceError as e:
                broken[kind] = str(e)  # the code can still be read
                return ""

        async def prepare() -> None:
            """Install the packages and run the project's own tests, while the agents read."""
            self._step(ws, "setup")
            kinds = [k for k, there in (("py", any(f.endswith(".py") for f in tracked)),
                                        ("js", packages)) if there]
            problems = await asyncio.gather(*(set_up(k) for k in kinds))
            result["setup_problem"] = "; ".join(x for x in problems if x)
            result["untested"] = next(iter(broken.values()), "")
            self._step(ws, "setup", done=True)
            if "py" in kinds:
                suites.append(("pytest", "py", lambda root, alone=False: self._pytest(python, root, paths)))
            for p in packages:
                for tool in ([p.runner] if p.runner else []) + (["node"] if p.node_tests else []):
                    where = "" if p.root == "." else f" in {p.root}"
                    suites.append((LABEL[tool] + where, "js", lambda root, alone=False, p=p, tool=tool:
                                   self._js_test(d, root, packages, p, tool, alone=alone)))
            suites[:] = [x for x in suites if x[1] not in broken]
            self._step(ws, "tests", ", ".join(x[0] for x in suites))
            await asyncio.to_thread(_rmtree, work)
            first = await make_copy("original")
            base_runs.extend(await asyncio.gather(*(start(first, True) for _, _, start in suites)))
            if suites or not broken:
                result["tests"] = summarize_tests(merge_runs(
                    [(x[0], run) for x, run in zip(suites, base_runs)]))
            self._step(ws, "tests", done=True)

        def test_hint(f: str) -> str:
            if is_test_file(f):
                return ""
            if f.endswith(".py"):
                return "test with pytest"
            if is_js(f):
                return {"node": "test with node:test", "vitest": "test with vitest"}.get(
                    runner_for(f, packages, tests), "test with jest")
            return 'leave "test" empty'

        hints = {f: test_hint(f) for f in sources}

        if not self.has_key():
            await prepare()
            result["complete"] = False
            return done("The agents need a key for at least one AI service in .env, so only the "
                        "project's own tests ran.")
        if not any(not is_test_file(f) for f in sources) or not batches:
            await prepare()
            return done("Only test files changed, so there was nothing to review.")

        system = PROMPT_PATH.read_text(encoding="utf-8")
        findings: list[dict] = []
        errors: list[str] = []
        finished = 0
        # Every part is read more than once, each time looking for other kinds of mistakes.
        passes = max(min(2, self.n), -(-self.n // len(batches)))
        asked = passes * len(batches)
        race: dict[str, list] = {"agents": [], "fixes": []}
        self._live(ws, race=race)

        def racer(files: dict, focus: str) -> dict:
            names = [PurePosixPath(p).name for p in files]
            slot = {"n": len(race["agents"]) + 1, "files": names[:3], "more": max(0, len(names) - 3),
                    "focus": focus, "state": "reading", "found": 0, "seconds": None,
                    "started": time.time()}
            race["agents"].append(slot)
            return slot

        def raced(slot: dict, state: str, found: int = 0, model: str = "") -> None:
            slot.update(state=state, found=found, seconds=round(time.time() - slot["started"], 1),
                        model=model)

        used: list[str] = []  # the models that answered, in the order they first did
        answered_by = getattr(self.llm, "answered_by", lambda: "")

        async def ask(user: str, agent: int) -> tuple[list[dict], str]:
            for left in reversed(range(AGENT_TRIES)):
                try:
                    text = await self.llm.complete_json(self.model, system, user)
                    model = answered_by()
                    if model and model not in used:
                        used.append(model)
                    return [{**f, "agent": agent} for f in parse_findings(text)], model
                except Exception as e:  # noqa: BLE001 - timeout, 429, network, bad reply
                    if not left:
                        raise
                    if not isinstance(e, ValueError):
                        await asyncio.sleep(1.0 * (AGENT_TRIES - left))
            return [], ""

        async def agent(i: int) -> None:
            nonlocal finished
            part, turn = i % len(batches), i // len(batches)
            user = build_prompt(batches[part], contexts[part], diff, None,
                                " ".join(FOCUS[turn % len(FOCUS)::passes]), hints)
            slot = racer(batches[part], ", ".join(FOCUS_NAMES[turn % len(FOCUS)::passes]))
            try:
                found, model = await ask(user, i)
                findings.extend(found)
                raced(slot, "done", len(found), model)
            except Exception as e:  # noqa: BLE001
                kind = "" if isinstance(e, ValueError) else f"{type(e).__name__}: "
                errors.append(f"{kind}{str(e)[:200]}")
                raced(slot, "failed")
            finished += 1
            self._step(ws, "agents", f"{finished} of {asked} agents finished")

        async def repair(f: dict) -> dict:
            """Ask once more for a fix whose edits are not in the code word for word."""
            f = find_file(f, sources)
            files = near_files(f, sources)
            if not files or locate(f, sources):
                return f
            old = json.dumps({**{k: f[k] for k in ("title", "why", "severity", "test")},
                              "edits": [e.to_dict() for e in f["edits"]]}, ensure_ascii=False)
            user = build_prompt(files, {}, "", None, "Return this one finding again, corrected. "
                                'An "old" text in it is not in the file exactly once, or the file '
                                "is wrong. Use the file the code is really in, copy the text from "
                                "it character for character, and drop the finding if the bug "
                                f"is not really there.\n{old}", hints)
            try:
                again = [find_file(g, sources) for g in (await ask(user, f["agent"]))[0]]
                return next((g for g in again if locate(g, sources)), f)
            except Exception:  # noqa: BLE001
                return f

        async def read_code() -> None:
            self._step(ws, "agents", f"0 of {asked} agents finished")
            await asyncio.gather(*(agent(i) for i in range(asked)))
            # Every fix whose edit is not in the code word for word goes back once; the others stay.
            findings[:] = await asyncio.gather(*(repair(f) for f in findings))
            self._step(ws, "agents", done=True)

        async def explain_failures() -> None:
            """Agents that also see which of the project's tests fail, and what those tests do."""
            failing = " ".join(result["tests"]["failing"])
            shown = {f: t for f, t in tests.items() if PurePosixPath(f).name.split(".")[0] in failing}
            shown = (split_files(shown, 1, PART_CONTEXT)[0] or [{}])[0]
            words = " ".join(shown.values())
            parts = sorted(range(len(batches)), key=lambda n: -sum(
                PurePosixPath(f).name.split(".")[0] in words for f in batches[n]))[:2]

            async def one(i: int) -> None:
                part = parts[i % len(parts)]
                user = build_prompt(batches[part], {**contexts[part], **shown}, diff,
                                    result["tests"], TEST_FOCUS, hints)
                slot = racer(batches[part], "failing tests")
                try:
                    found, model = await ask(user, asked + i)
                except Exception:
                    raced(slot, "failed")
                    raise
                raced(slot, "done", len(found), model)
                for f in found:
                    extra.append(await repair(f))

            _, late = await asyncio.wait([asyncio.create_task(one(i)) for i in range(4)],
                                         timeout=EXPLAIN_TIMEOUT)
            for task in late:
                task.cancel()
            await asyncio.gather(*late, return_exceptions=True)

        def kind_of(path: str) -> str:
            return "py" if path.endswith(".py") else "js" if is_js(path) else ""

        async def before_tests(fixes: list[dict]) -> None:
            """Run the fixes' own tests on the code as it is: f["before"] is what each one said.

            A test that passes here proves nothing, so most bad ideas end before anything is spent
            on them. One run covers every Vitest or Jest test of a package."""
            original = await make_copy(f"before-{uuid.uuid4().hex[:8]}")
            jobs = []
            together: dict[tuple, list[dict]] = {}

            async def single(f: dict, start) -> None:
                f["before"] = _single(await start)

            async def shared(package: JsPackage, tool: str, group: list[dict]) -> None:
                run = await self._js_test(d, original, packages, package, tool,
                                          [f["test_file"] for f in group], alone=True)
                for f in group:
                    mark = PurePosixPath(f["test_file"]).name
                    f["before"] = _single({"cases": {
                        k: v for k, v in (run["cases"] or {}).items() if mark in k}})

            for f in fixes:
                kind = kind_of(f["path"])
                f["before"], f["test_file"] = None, ""
                if not kind:
                    f["test"] = ""
                if not f["test"].strip() or kind in broken:
                    continue
                mark = uuid.uuid4().hex[:8]
                if kind == "py":
                    f["test_file"] = name = f"test_antibody_{mark}.py"
                    jobs.append(single(f, self._pytest(python, original, paths, name)))
                else:
                    package = package_of(f["path"], packages)
                    f["tool"] = tool = "node" if uses_node_test(f["test"]) else package.runner or "node"
                    f["test_file"] = name = test_path(f["path"], mark, f["test"], tool)
                    if tool == "node":  # quick to start, and its report does not name files
                        jobs.append(single(f, self._js_test(d, original, packages, package, tool, [name])))
                    else:
                        together.setdefault((package.root, tool), []).append(f)
                (original / name).write_text(f["test"], encoding="utf-8")
            jobs += [shared(package_of(g[0]["path"], packages), tool, g)
                     for (_, tool), g in together.items()]
            await asyncio.gather(*jobs)

        def candidates(groups: list[list[dict]]) -> list[dict]:
            return [f for g in groups for f in g[:MAX_TRIES]]

        extra: list[dict] = []
        preparing = asyncio.create_task(prepare())
        try:
            await read_code()
            await preparing
        finally:
            preparing.cancel()  # only still running when something above failed
            await asyncio.gather(preparing, return_exceptions=True)
        # Try the tests of the first answers while a few more agents look at the failing tests.
        early = [before_tests(candidates(group_findings(findings, sources)[0]))]
        if result["tests"] and result["tests"]["failing"]:
            early.append(explain_failures())
        await asyncio.gather(*early)
        findings += extra
        result["agents"] = {"asked": asked, "failed": len(errors), "model": ", ".join(used) or self.model,
                            "error": errors[0] if errors else ""}
        if len(errors) == asked:
            result["complete"] = False
            return done("None of the agents could answer, so the code was not reviewed.")
        if broken:
            result["complete"] = False  # the next check starts over, with tests

        groups, result["rejected"] = group_findings(findings, sources)
        placed = {id(f) for g in groups for f in g}
        # Every idea that does not make it, and why, so anyone can judge how good the review was.
        thrown = [{"title": f["title"], "line": f.get("line", 0),
                   "path": f.get("path") or (f["edits"][0].path if f["edits"] else ""),
                   "reason": "its change does not match the code"}
                  for f in findings if id(f) not in placed]
        why_out: dict[int, str] = {}
        race["fixes"] = [{"title": g[0]["title"], "path": g[0]["path"], "line": g[0]["line"],
                          "state": "waiting", "note": ""} for g in groups]

        def show_fixes(testing: set = frozenset(), final: list | None = None) -> None:
            for n, fx in enumerate(race["fixes"]):
                if final is not None:
                    fx.update(state=final[n]["status"] if final[n] else "thrown",
                              note="" if final[n] else why_out.get(n, "no fix held up"))
                elif n in best and best[n]["status"] in ("proven", "tested"):
                    fx.update(state=best[n]["status"], note="")
                elif n in testing:
                    fx.update(state="testing", note="")
                elif n not in open_groups and n not in best:
                    fx.update(state="thrown", note=why_out.get(n, "no fix held up"))
        self._step(ws, "verify", f"testing {len(groups)} possible fixes together")
        self._live(ws, suspects=[{k: g[0][k] for k in ("title", "path", "line")}
                                 for g in groups])

        picked = candidates(groups)
        await before_tests([f for f in picked if "before" not in f])
        # Only fixes whose test notices the bug, or that have none, are worth trying.
        tries = [[f for f in g[:MAX_TRIES] if f["before"] != "pass"] for g in groups]
        for n, g in enumerate(tries):
            if not g:
                why_out[n] = "its test passed on the code as it is, so it showed no bug"

        async def edited_copy(f: dict) -> Path | None:
            root = await make_copy(f"fix-{uuid.uuid4().hex[:8]}")
            try:
                f["diff"] = apply_edits(root, f["edits"], allowed_prefix="")
                for p in {e.path for e in f["edits"]}:
                    if p.endswith(".py"):
                        ast.parse((root / p).read_text(encoding="utf-8"))
                    elif p.endswith(".json") and _is_json(texts[p]):
                        json.loads((root / p).read_text(encoding="utf-8"))
            except (EditError, SyntaxError, ValueError):
                return None
            return root if f["diff"] else None

        async def after_test(f: dict, root: Path) -> str | None:
            """The fix's own test, with the fix."""
            name = f["test_file"]
            if not name:
                return None
            (root / name).write_text(f["test"], encoding="utf-8")
            if kind_of(f["path"]) == "py":
                run = await self._pytest(python, root, paths, name)
            else:
                run = await self._js_test(d, root, packages, package_of(f["path"], packages),
                                          f["tool"], [name])
            (root / name).unlink()
            return _single(run)

        def suites_for(fixes: list[dict]) -> list[tuple]:
            # Python tests can't notice a JS fix and the other way round; anything else might matter.
            kinds = {kind_of(e.path) for f in fixes for e in f["edits"]}
            return [(n, start, base_runs[n]["cases"]) for n, (_, kind, start) in enumerate(suites)
                    if base_runs[n]["cases"] and ("" in kinds or kind in kinds)]

        async def project_tests(root: Path, mine: list[tuple], alone: bool = False) -> dict | None:
            done_runs = await asyncio.gather(*(start(root, alone) for _, start, _ in mine))
            runs = [(n, run["cases"]) for (n, _, _), run in zip(mine, done_runs)]
            if all(c is None for _, c in runs):
                return None
            return {f"{n}:{k}": v for n, c in runs for k, v in (c or {}).items()}

        def base_cases(mine: list[tuple]) -> dict:
            return {f"{n}:{k}": v for n, _, c in mine for k, v in c.items()}

        async def all_harmless(fixes: list[dict]) -> bool:
            """True if the project's tests give the same results with all these fixes applied."""
            if len(fixes) < 2 or not (mine := suites_for(fixes)):
                return False
            root = await make_copy(f"all-{uuid.uuid4().hex[:8]}")
            try:
                for f in fixes:
                    apply_edits(root, f["edits"], allowed_prefix="")
            except EditError:
                return False
            return await project_tests(root, mine, True) == base_cases(mine)

        async def decide(f: dict, root: Path, before, after, harmless: bool) -> dict:
            mine = suites_for([f])
            base = base_cases(mine)
            fixed = base if harmless else await project_tests(root, mine) if mine else None
            status, proof = judge(before, after, base, fixed)
            if status == "rejected" and "project's tests" in proof:
                # Once more: a test that only fails now and then must not cost a good fix.
                status, proof = judge(before, after, base, await project_tests(root, mine))
            kind = kind_of(f["path"])
            if status == "suggested" and kind in broken:
                proof = f"not tested, so read it before using it. {broken[kind]}"
                f["untested"] = True
            elif status == "suggested" and not kind:
                proof = NO_TESTS
            return {**f, "status": status, "proof": proof}

        async def try_round(fixes: list[dict]) -> list[dict]:
            copies = await asyncio.gather(*(edited_copy(f) for f in fixes))
            alive = [(f, root) for f, root in zip(fixes, copies) if root]
            for f, root in zip(fixes, copies):
                if not root:
                    why_out[f["group"]] = "the fix could not be applied to the code"
            # Own tests first, without the whole suite slowing them down; then the project's
            # tests once, on all the fixes that are left.
            after = await asyncio.gather(*(after_test(f, root) for f, root in alive))
            for (f, _), a in zip(alive, after):
                if a == "fail":
                    why_out[f["group"]] = "its own test still failed with the fix"
            alive = [(f, root, f["before"], a) for (f, root), a in zip(alive, after) if a != "fail"]
            harmless = await all_harmless([f for f, *_ in alive])
            return await asyncio.gather(*(decide(*x, harmless) for x in alive))

        # For each bug: the first fix a test backs, else the first that does no harm.
        open_groups = {n: g for n, g in enumerate(tries) if g}
        best: dict[int, dict] = {}
        show_fixes()
        for turn in range(MAX_TRIES):
            fixes = [{**g[turn], "group": n} for n, g in open_groups.items() if len(g) > turn]
            if not fixes:
                break
            show_fixes({f["group"] for f in fixes})
            for res in await try_round(fixes):
                n = res.pop("group")
                if res["status"] == "rejected":
                    why_out[n] = res["proof"]
                if res["status"] in ("proven", "tested"):
                    best[n] = res
                    open_groups.pop(n)
                elif res["status"] == "suggested":
                    best.setdefault(n, res)
            for n, g in list(open_groups.items()):
                if len(g) <= turn + 1:
                    open_groups.pop(n)  # no fix left to try
            show_fixes()
        settled = [None if n not in best else {
            "id": uuid.uuid4().hex[:8], "edits": [e.to_dict() for e in best[n]["edits"]],
            **{k: best[n][k] for k in ("title", "why", "severity", "path", "line", "diff",
                                       "test", "status", "proof")},
            "untested": best[n].get("untested", False),
            "votes": len({f["agent"] for f in g})} for n, g in enumerate(groups)]
        async def second_opinion(n: int, f: dict) -> None:
            """A failing project test is proof enough; anything less gets a second agent."""
            if f["status"] == "proven":
                return
            user = build_prompt({f["path"]: sources[f["path"]][:SOURCE_BUDGET]},
                                next((c for b, c in zip(batches, contexts) if f["path"] in b), {}),
                                "", None,
                                f"Claimed bug: {f['title']}\nCause given: {f['why']}\n"
                                f"Proposed fix:\n```diff\n{f['diff']}\n```\n"
                                f"Its test:\n```\n{f['test']}\n```", hints)
            try:
                answer = parse_verdict(await self.llm.complete_json(
                    self.model, SECOND_PATH.read_text(encoding="utf-8"), user))
            except Exception:  # noqa: BLE001 - no answer is no reason to drop a tested fix
                return
            if answer.get("real") is False:
                why_out[n] = f"a second agent found no bug: {str(answer.get('reason', ''))[:300]}"
                settled[n] = None
            elif answer.get("real") is True:
                f["proof"] += ". A second agent read the code and agrees"

        if settings.DOUBLE_CHECK:
            self._step(ws, "verify", "a second agent reads each bug")
            await asyncio.gather(*(second_opinion(n, f) for n, f in enumerate(settled) if f))
        show_fixes(final=settled)
        kept = [s for s in settled if s]
        result["rejected"] += len(settled) - len(kept)
        thrown += [{"title": g[0]["title"], "path": g[0]["path"], "line": g[0]["line"],
                    "reason": why_out.get(n, "no fix held up")}
                   for n, g in enumerate(groups) if not settled[n]]
        result["thrown_out"] = thrown
        result["findings"] = sorted(kept, key=lambda s: ("proven", "tested", "suggested").index(s["status"]))
        return done()
