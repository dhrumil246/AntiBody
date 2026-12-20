"""JavaScript and TypeScript: file rules, the diagram, and tests that really run."""
import asyncio
import json
import shutil
import subprocess

import pytest

from antibody.files import is_test_file, readable, reviewable
from antibody.js_tests import (JsPackage, find_packages, link_packages, read_report, runner_for,
                               test_path as where_test_goes)
from antibody.project_map import build_map
from antibody.workspaces import _rmtree, merge_runs, pull_request_text, summarize_tests
from tests.test_workspaces import _check, _commit, _reply, _spaces, origin  # noqa: F401

needs_node = pytest.mark.skipif(not shutil.which("npm"), reason="needs Node.js")


def test_secrets_pictures_and_generated_files_are_never_sent():
    for f in ("src/a.ts", "Main.java", "style.css", "Dockerfile", "README.md", ".env.example",
              "db/schema.sql", "go.mod", "secrets.py", "environment.ts"):
        assert reviewable(f), f
    for f in (".env", "api/.env.local", ".env.production", ".npmrc", "id_rsa", "cert.pem",
              "credentials.json", "config/secrets.yml", "terraform.tfvars", "package-lock.json",
              "node_modules/x/i.js", "dist/app.js", "lib/jquery.min.js", "data.csv"):
        assert not reviewable(f), f
    assert readable(b"a\r\nb") == "a\nb"
    assert readable(b"\x89PNG\0") is None and readable(b"\xff\xfe") is None
    assert readable(b"-----BEGIN RSA PRIVATE KEY-----\n") is None
    assert readable(b"x=1;" * 5000) is None
    assert is_test_file("a/b.test.tsx") and is_test_file("__tests__/a.js") and not is_test_file("a.ts")


def test_js_diagram():
    m = build_map({
        "src/app.ts": 'import express from "express";\nimport { total as sum } from "./lib";\n'
                      'import * as store from "@/store.js";\nimport fs from "node:fs";\n'
                      '// import x from "./ghost"\nconst app = express();\n'
                      'app.get("/cart", (req, res) => {\n  res.json(show([1]));\n});\n'
                      'export const show = (items: number[]): string => {\n'
                      '  const s = "}{ total(";\n  return s + sum(items) + store.load();\n};\n',
        "src/lib/index.ts": 'export * from "./price";\n',
        "src/lib/price.ts": "export function total(a: number[]) {\n  return tax(a[0]);\n}\n\n"
                            "const tax = (n: number) => n * 2;\n",
        "src/store.ts": "export async function load() {\n  return 1;\n}\nclass Db {\n  open() {\n"
                        "    return this.ping();\n  }\n  ping() {\n    return 1;\n  }\n}\n",
        "src/Page.tsx": 'import Card from "./Card";\nexport default function Page() {\n'
                        "  return <p>Don't <Card /></p>;\n}\n",
        "src/Card.tsx": "function Card() {\n  return null;\n}\nexport default Card;\n",
        "Main.java": "class Main {\n}\n\n\n",
        "run.py": "def go():\n    return 1\n"})
    files = {f["path"]: f for f in m["files"]}
    calls = {(p, fn["name"]): fn["calls"] for p, f in files.items() for fn in f["functions"]}
    assert calls[("src/app.ts", "show")] == [["src/lib/price.ts", "total"], ["src/store.ts", "load"]]
    assert calls[("src/app.ts", "GET /cart")] == [["src/app.ts", "show"]]
    assert calls[("src/lib/price.ts", "total")] == [["src/lib/price.ts", "tax"]]
    assert calls[("src/Page.tsx", "Page")] == [["src/Card.tsx", "Card"]]
    assert calls[("src/store.ts", "Db.open")] == [["src/store.ts", "Db.ping"]]
    show = next(f for f in files["src/app.ts"]["functions"] if f["name"] == "show")
    assert (show["line"], show["end"]) == (10, 13)
    assert ["src/app.ts", "src/lib/index.ts"] in m["edges"]
    assert [e["name"] for e in m["external"]] == ["express"]
    assert "Main.java" in files and "run.py" in files


def test_only_plain_npm_packages(tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "package.json").write_text(json.dumps({
        "scripts": {"postinstall": "evil"}, "devDependencies": {"vitest": "^2.1.5"},
        "dependencies": {"ok": ">=1 <3 || 4.x", "a": "git+https://x/y", "b": "file:../..",
                         "c": "user/repo", "d": "npm:other@1", "../e": "1", "f": "http://x/a.tgz",
                         "g": "latest", "h": "workspace:*"}}))
    (tmp_path / "web" / "package-lock.json").write_text("{}")
    tests = {"web/a.test.ts": 'import { it } from "vitest"',
             "api/b.test.ts": 'import { test } from "node:test"'}
    web, top = find_packages(tmp_path, ["web/package.json", *tests], tests)
    assert web.manifest["dependencies"] == {"ok": ">=1 <3 || 4.x", "g": "latest"}
    assert len(web.refused) == 7 and web.lock is None and "scripts" not in web.manifest
    assert (web.runner, web.node_tests) == ("vitest", [])
    assert (top.root, top.runner, top.node_tests) == (".", None, ["api/b.test.ts"])
    packages = [web, top]
    assert runner_for("web/x.ts", packages, tests) == "vitest"
    assert runner_for("api/x.ts", packages, tests) == "node"
    assert where_test_goes("web/x.tsx", "1", "", "vitest") == "web/antibody_1.test.tsx"
    assert where_test_goes("api/x.ts", "1", "<a/>", "node") == "api/antibody_1.test.ts"


def test_reports():
    jest = {"testResults": [
        {"name": "C:\\w\\fix-1\\a.test.js", "status": "failed", "assertionResults": []},
        {"name": "C:\\w\\fix-1\\b.test.js", "status": "passed",
         "assertionResults": [{"fullName": "adds", "status": "passed"}]}]}
    assert read_report(json.dumps(jest).encode(), "jest", ["C:\\w\\fix-1"]) == {
        "a.test.js": "error", "b.test.js::adds": "pass"}
    assert read_report(b"nonsense", "jest", []) is None is read_report(b"<x", "vitest", [])
    ran = {"cases": {"a": "pass"}, "output": "", "timed_out": False}
    broken = {"cases": None, "output": "no config", "timed_out": False}
    t = summarize_tests(merge_runs([("Vitest", ran), ("Jest", broken)]))
    assert t["status"] == "passed" and t["not_run"] == ["Jest"] and "no config" in t["output"]
    assert summarize_tests(merge_runs([("Jest", broken)]))["status"] == "error"
    assert summarize_tests(merge_runs([]))["status"] == "none"


def test_removing_a_copy_keeps_the_shared_packages(tmp_path):
    kept = tmp_path / "node" / "0" / "node_modules" / "left"
    kept.mkdir(parents=True)
    (kept / "index.js").write_text("1")
    copy = tmp_path / "work" / "one"
    copy.mkdir(parents=True)
    link_packages(copy, [JsPackage(".")], tmp_path / "node")
    assert (copy / "node_modules" / "left" / "index.js").read_text() == "1"
    _rmtree(tmp_path / "work")
    assert not copy.exists() and (kept / "index.js").exists()


TS_BUG = "export function total(prices: number[]): number {\n  return prices.slice(1).reduce((a, b) => a + b, 0);\n}\n"
TS_TEST = ('import assert from "node:assert/strict";\nimport { test } from "node:test";\n'
           'import { total } from "./calc.ts";\n')
JS_FINDING = {"title": "Total skips the first price", "why": "slice(1)", "severity": "high",
              "edits": [{"path": "src/calc.ts", "old": "prices.slice(1).reduce", "new": "prices.reduce"}],
              "test": TS_TEST + 'test("total", () => assert.equal(total([1, 2]), 3));\n'}


def _js_project(origin):  # noqa: F811
    (origin / "src").mkdir()
    _commit(origin, {"src/calc.ts": TS_BUG, "page.css": "a { color: rd; }\n", ".env": "KEY=hidden\n",
                     "src/calc.test.ts": TS_TEST + 'test("empty", () => assert.equal(total([]), 0));\n'})


@needs_node
def test_a_typescript_fix_is_tested(tmp_path, origin):  # noqa: F811
    _js_project(origin)
    css = {"title": "The link has no colour", "why": "typo", "severity": "low", "test": "x",
           "edits": [{"path": "page.css", "old": "rd;", "new": "red;"}]}
    breaks = {**JS_FINDING, "edits": [{**JS_FINDING["edits"][0], "new": "[9, ...prices].reduce"}], "test": ""}

    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(breaks), _reply(JS_FINDING, css)], n=2)
        ws = await _check(spaces)
        return ws, spaces.llm.calls

    ws, calls = asyncio.run(go())
    assert ws["error"] is None
    r = ws["result"]
    assert r["tests"]["status"] == "passed" and r["tests"]["passed"] == 2  # one pytest, one node
    ts, style = r["findings"]
    assert (ts["path"], ts["line"], ts["status"]) == ("src/calc.ts", 2, "tested")
    assert style["status"] == "suggested" and "can't run tests" in style["proof"] and not style["test"]
    sent = calls[0]["user"]
    assert "### src/calc.ts (test with node:test)\n```typescript" in sent
    assert '### page.css (leave "test" empty)\n```css' in sent and "hidden" not in sent
    assert "```ts\n" in pull_request_text(ts)[1]
    assert {"src/calc.ts", "calc.py", "page.css"} <= {f["path"] for f in r["map"]["files"]} | {"page.css"}


def test_old_python_only_results_get_a_full_check(tmp_path, origin):  # noqa: F811
    async def go():
        spaces = _spaces(tmp_path, origin, [_reply()])
        ws = await _check(spaces)
        d = await spaces._dir(ws["id"])
        ws["result"].pop("scope")
        spaces._save(d, ws)
        first = await _check(spaces)
        return first, await _check(spaces)

    first, second = asyncio.run(go())
    assert first["result"]["base"] is None and first["result"]["agents"]
    assert second["result"]["message"] == "No new commits since the last check."


def _docker(image):
    try:
        return subprocess.run(["docker", "image", "inspect", image], capture_output=True,
                              timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


@pytest.mark.skipif(not (_docker("node:22-slim") and _docker("python:3.12-slim")), reason="needs Docker")
def test_vitest_in_a_container(tmp_path, origin):  # noqa: F811
    from antibody.sandbox import Sandbox
    (origin / "web app").mkdir()
    (origin / "web").mkdir()
    escape = ('import { expect, it } from "vitest";\nimport { writeFileSync } from "node:fs";\n'
              'import { total } from "./calc";\n'
              'it("empty", () => expect(total([])).toBe(0));\n'
              'it("no network", async () => { await expect(fetch("https://registry.npmjs.org")).rejects.toThrow(); });\n'
              'it("no writing", () => { expect(() => writeFileSync("/src/x", "1")).toThrow();'
              ' expect(() => writeFileSync("/env/x", "1")).toThrow(); });\n')
    for f in ("calc.py", "test_calc.py"):
        (origin / f).unlink()
    _commit(origin, {"web/package.json": '{"type":"module","scripts":{"preinstall":"exit 1"},'
                                         '"devDependencies":{"vitest":"^2.1.5"}}',
                     "web/calc.ts": TS_BUG, "web/calc.test.ts": escape})
    f = {**JS_FINDING, "edits": [{**JS_FINDING["edits"][0], "path": "web/calc.ts"}],
         "test": 'import { expect, it } from "vitest";\nimport { total } from "./calc";\n'
                 'it("total", () => expect(total([1, 2])).toBe(3));\n'}

    async def go():
        spaces = _spaces(tmp_path, origin, [_reply(f)])
        spaces.sandbox = Sandbox()
        ws = await _check(spaces)
        await spaces.remove(ws["id"])
        return ws

    ws = asyncio.run(go())
    assert ws["error"] is None, ws["error"]
    r = ws["result"]
    assert r["setup_problem"] == "" and r["tests"]["passed"] == 3, r["tests"]
    assert [x["status"] for x in r["findings"]] == ["tested"]
    left = subprocess.run(["docker", "volume", "ls", "-q", "--filter", "name=antibody-"], capture_output=True)
    assert b"-js" not in left.stdout or r  # other workspaces may keep theirs
