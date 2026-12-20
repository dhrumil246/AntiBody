"""Install the packages of JavaScript and TypeScript projects, and run their tests.

Works with Vitest, Jest (also through react-scripts) and Node's own test runner. Packages come from
the public npm registry only and their install scripts never run. Tests run on this machine with no
secrets in the environment, or in a container when the workspace has a sandbox.
"""
import asyncio
import hashlib
import json
import os
import re
import shutil
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from antibody import settings
from antibody.family import run_family
from antibody.files import TS, ext, is_js, is_test_file
from antibody.github import WorkspaceError, run
from antibody.runner import ENV_ALLOWLIST

REGISTRY = settings.NPM_REGISTRY
MAX_PACKAGES = 4  # package.json folders set up per project
GROUPS = ("dependencies", "devDependencies", "optionalDependencies")
# A version, a range or a tag. No links, files, git repos or other names.
PLAIN_VERSION = re.compile(r"^(?!.*(://|@|^[\w.-]+/))[\w.*^~<>=|\s+-]*$")
BAD = {"fail": 3, "error": 2, "pass": 1, "skip": 0}
ENTRY = {"vitest": "node_modules/vitest/vitest.mjs", "jest": "node_modules/jest/bin/jest.js",
         "react-scripts": "node_modules/react-scripts/bin/react-scripts.js"}
TESTED_WITH = [["Python", ["pytest"]],
               ["JavaScript and TypeScript", ["Vitest", "Jest", "Node's test runner"]]]
LABEL = {"vitest": "Vitest", "jest": "Jest", "react-scripts": "Jest", "node": "Node's test runner"}


@dataclass
class JsPackage:
    """A folder with a package.json, or the whole project when there is none."""
    root: str  # "." or a path inside the repo
    runner: str | None = None  # vitest, jest or react-scripts
    node_tests: list[str] = field(default_factory=list)  # paths from root
    manifest: dict = field(default_factory=dict)
    refused: list[str] = field(default_factory=list)
    lock: bytes | None = None

    def owns(self, path: str) -> bool:
        return self.root == "." or path.startswith(f"{self.root}/")

    def relative(self, path: str) -> str:
        return path if self.root == "." else path[len(self.root) + 1:]


def uses_node_test(source: str) -> bool:
    return bool(re.search(r"""["']node:test["']""", source))


def _safe_lock(data: bytes) -> bool:
    try:
        packages = json.loads(data)["packages"]
        return all(not p.get("link") and (p.get("resolved") or REGISTRY).startswith(REGISTRY)
                   for p in packages.values())
    except (ValueError, KeyError, AttributeError, TypeError):
        return False


def find_packages(repo: Path, files: list[str], tests: dict[str, str]) -> list[JsPackage]:
    """tests: test file -> its source. Nearest package.json first decides for a file."""
    out = []
    for f in sorted((f for f in files if PurePosixPath(f).name == "package.json"),
                    key=lambda f: (f.count("/"), f)):
        root = str(PurePosixPath(f).parent)
        if f.count("/") > 2 or "node_modules" in f or not re.fullmatch(r"[\w./-]+", root):
            continue
        try:
            data = json.loads((repo / f).read_text("utf-8-sig"))
            wants = {g: {str(k): str(v) for k, v in (data.get(g) or {}).items()} for g in GROUPS}
        except (ValueError, AttributeError, OSError):
            continue
        p = JsPackage(root)
        p.manifest = {"name": "project", "version": "0.0.0", "private": True}
        for g, items in wants.items():
            good = {k: v for k, v in items.items()
                    if PLAIN_VERSION.match(v) and re.fullmatch(r"(@[\w.-]+/)?[\w.-]+", k)}
            p.refused += [f"{k} {v}" for k, v in items.items() if k not in good]
            if good:
                p.manifest[g] = good
        names = {k for g in GROUPS for k in p.manifest.get(g, {})}
        p.runner = next((r for r in ("vitest", "jest", "react-scripts") if r in names), None)
        lock = repo / root / "package-lock.json"
        if not p.refused and lock.is_file() and _safe_lock(data := lock.read_bytes()):
            p.lock = data
        out.append(p)
        if len(out) == MAX_PACKAGES:
            break
    if not any(p.root == "." for p in out):
        out.append(JsPackage("."))  # files outside every package, or no package at all
    for f, source in tests.items():
        if is_js(f) and uses_node_test(source):
            p = package_of(f, out)
            p.node_tests.append(p.relative(f))
    return out


def package_of(path: str, packages: list[JsPackage]) -> JsPackage:
    return max((p for p in packages if p.owns(path)), key=lambda p: len(p.root) * (p.root != "."))


def runner_for(path: str, packages: list[JsPackage], tests: dict[str, str]) -> str:
    """The test tool used nearest to this file, so a new test fits in with its neighbours."""
    package = package_of(path, packages)
    parts = PurePosixPath(path).parts

    def shared(f: str) -> int:
        n = 0
        for a, b in zip(parts[:-1], PurePosixPath(f).parts[:-1]):
            if a != b:
                break
            n += 1
        return n

    near = sorted((f for f in tests if is_js(f) and package_of(f, packages) is package),
                  key=lambda f: (-shared(f), f))
    if near:
        if uses_node_test(tests[near[0]]):
            return "node"
        return package.runner or "node"
    return package.runner or "node"


def test_path(edited: str, name: str, source: str, runner: str) -> str:
    """Where an agent's test goes: beside the file it tests, where imports and settings fit."""
    markup = ext(edited) in (".tsx", ".jsx") or re.search(r"<\w[^<>]*/>|</\w+>", source)
    end = ("ts" if ext(edited) in TS else "js") + ("x" if markup and runner != "node" else "")
    folder = PurePosixPath(edited).parent
    return str(folder / f"antibody_{name}.test.{end}")


def test_env(workers: int) -> dict[str, str]:
    most = str(workers)
    return {"CI": "1", "NO_COLOR": "1", "VITEST_MAX_THREADS": most, "VITEST_MIN_THREADS": "1",
            "VITEST_MAX_FORKS": most, "VITEST_MIN_FORKS": "1", "VITEST_MAX_WORKERS": most}


def command(runner: str, report: str, node_tests: list[str], targets: list[str],
            workers: int = 2) -> list[str]:
    """Arguments for `node`, run from the package's folder."""
    # Targets are tests an agent wrote. They get more time, as a busy machine runs timers late.
    ms = str(settings.AGENT_TEST_S * 1000)
    slow = [f"--test-timeout={ms}", f"--testTimeout={ms}"] if targets else []
    if runner == "node":
        return ["--test", f"--test-concurrency={workers}", *slow[:1],
                "--test-reporter=junit", f"--test-reporter-destination={report}",
                "--test-reporter=spec", "--test-reporter-destination=stdout",
                *(targets or node_tests)]
    if runner == "vitest":
        skip = [] if targets else [x for f in node_tests for x in ("--exclude", f)]
        return [ENTRY["vitest"], "run", "--reporter=default", "--reporter=junit",
                f"--outputFile.junit={report}", *skip, *slow[1:], *targets]
    return [ENTRY[runner], *(["test"] if runner == "react-scripts" else []), "--ci",
            "--watchAll=false", f"--maxWorkers={workers}", "--passWithNoTests", "--json",
            f"--outputFile={report}", *slow[1:], *(["--runTestsByPath", *targets] if targets else [])]


def read_report(data: bytes, runner: str, roots: list[str]) -> dict[str, str] | None:
    """test name -> pass | fail | error | skip. None if the report can't be read."""
    out: dict[str, str] = {}

    def clean(text: str) -> str:
        text = text.replace("\\", "/")
        for r in roots:  # every copy of a project has its own folder; names must still match
            text = text.replace(r.replace("\\", "/").rstrip("/") + "/", "")
        return text

    def add(name: str, state: str) -> None:
        name = clean(name)
        if name not in out or BAD[state] > BAD[out[name]]:
            out[name] = state

    if runner in ("jest", "react-scripts"):
        try:
            for f in json.loads(data)["testResults"]:
                if not f["assertionResults"] and f["status"] == "failed":
                    add(f["name"], "error")
                for a in f["assertionResults"]:
                    state = {"passed": "pass", "failed": "fail"}.get(a["status"], "skip")
                    add(f"{f['name']}::{a['fullName']}", state)
        except (ValueError, KeyError, TypeError):
            return None
        return out

    def walk(node: ET.Element, path: list[str]) -> None:
        for c in node:
            if c.tag == "testsuite":
                # Vitest names a suite after its file, and repeats that on each test.
                walk(c, path + ([c.get("name") or ""] if runner == "node" else []))
            elif c.tag == "testcase":
                kinds = {x.tag for x in c}
                state = ("fail" if "failure" in kinds else "error" if "error" in kinds
                         else "skip" if "skipped" in kinds else "pass")
                place = path if runner == "node" else [c.get("classname") or ""]
                add("::".join(x for x in (*place, c.get("name") or "") if x), state)

    try:
        walk(ET.fromstring(data), [])
    except ET.ParseError:
        return None
    return out


def finish(report: bytes, output: str, timed_out: bool, runner: str, roots: list[str]) -> dict:
    cases = read_report(report, runner, roots) if report and not timed_out else None
    if cases is None and "No test files found" in output:
        cases = {}
    output = re.sub(r"\x1b\[[0-9;]*m", "", output)
    for r in roots:
        output = output.replace(r, "").replace(r.replace("\\", "/"), "")
    return {"cases": cases, "output": output[-3000:], "timed_out": timed_out}


# ---- packages


def stage(packages: list[JsPackage], folder: Path) -> list[int]:
    """Write what npm needs, rebuilt from checked values. Returns the packages to install."""
    wanted = []
    for i, p in enumerate(packages):
        if not any(p.manifest.get(g) for g in GROUPS):
            continue
        d = folder / str(i)
        d.mkdir(parents=True)
        (d / "package.json").write_text(json.dumps(p.manifest), "utf-8")
        if p.lock:
            (d / "package-lock.json").write_bytes(p.lock)
        wanted.append(i)
    return wanted


def stamp(packages: list[JsPackage]) -> str:
    h = hashlib.sha256(b"js-1")
    for p in packages:
        h.update(json.dumps([p.root, p.manifest]).encode() + b"\0" + (p.lock or b""))
    return h.hexdigest()


async def install_here(packages: list[JsPackage], folder: Path, env: dict, timeout: float) -> str:
    """npm install on this machine into folder/<number>. Returns the problem, or ""."""
    npm = shutil.which("npm")
    if not npm or not shutil.which("node"):
        raise WorkspaceError("This project needs Node.js. Install it from nodejs.org")
    quiet = ["--ignore-scripts", "--no-audit", "--no-fund", "--loglevel=error", f"--registry={REGISTRY}"]
    problem = ""
    for i in stage(packages, folder):
        tries = ([["ci", *quiet]] if packages[i].lock else []) + [
            ["install", *quiet, "--no-package-lock", "--legacy-peer-deps"]]
        for args in tries:
            code, _, err = await run(npm, *args, cwd=folder / str(i), env=env, timeout=timeout)
            if code == 0:
                break
        else:
            problem = err.strip()[-500:] or "npm could not install the packages"
    return problem


def link_packages(root: Path, packages: list[JsPackage], folder: Path) -> None:
    """Give a copy of the project its installed packages without copying them."""
    for i, p in enumerate(packages):
        source, place = folder / str(i) / "node_modules", root / p.root / "node_modules"
        if not source.is_dir() or place.exists() or not place.parent.is_dir():
            continue
        if os.name == "nt":
            import _winapi
            _winapi.CreateJunction(str(source.resolve()), str(place.absolute()))
        else:
            place.symlink_to(source.resolve(), target_is_directory=True)


async def test_here(root: Path, package: JsPackage, runner: str, targets: list[str],
                    timeout: float, workers: int = 2) -> dict:
    """Run one test tool in a copy of the project, on this machine."""
    scratch = root.parent / f"{root.name}-{uuid.uuid4().hex[:6]}"
    home = scratch / "home"
    home.mkdir(parents=True)
    report, log = (scratch / "report").resolve(), scratch / "output.txt"
    env = {k: os.environ[k] for k in ENV_ALLOWLIST if k in os.environ}
    env.update(test_env(workers), HOME=str(home.resolve()), USERPROFILE=str(home.resolve()))
    node = shutil.which("node")
    if not node:
        raise WorkspaceError("This project needs Node.js. Install it from nodejs.org")
    with open(log, "wb") as f:
        timed_out = await run_family(
            node, *command(runner, str(report), package.node_tests, targets, workers),
            cwd=str((root / package.root).resolve()), env=env, stdout=f, stderr=f, timeout=timeout)
    data = report.read_bytes() if report.exists() else b""
    base = str((root / package.root).resolve())
    return finish(data, log.read_text("utf-8", "replace"), timed_out, runner, [base, str(root.resolve())])
