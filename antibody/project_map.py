"""A map of a project read from its code: files, what they import, and who calls what.

Nothing is run or guessed by a model, so the architecture diagram shows what the code really does.
Calls are matched by name; calls on objects of unknown type are left out rather than guessed.
Python, JavaScript and TypeScript are read in full; other code files are shown without lines.
"""
import ast
import sys
from collections import Counter
from pathlib import PurePosixPath

from antibody.files import is_js
from antibody.js_map import read_js

ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "route", "websocket"}
# Standard library modules worth showing, because they are a part of the architecture.
SHOWN_STDLIB = {"sqlite3": "SQLite"}
MAX_FILES = 600
MAX_EXTERNAL = 6
Func = ast.FunctionDef | ast.AsyncFunctionDef


def _find_module(name: str, importer: str, files: set[str]) -> str | None:
    """The project file for a dotted module name, seen from the file that imports it."""
    rel = name.replace(".", "/")
    folders = ["", "src", *(str(p) for p in PurePosixPath(importer).parents if str(p) != ".")]
    for folder in folders:
        base = f"{folder}/{rel}" if folder else rel
        for path in (f"{base}.py", f"{base}/__init__.py"):
            if path in files:
                return path
    return None


def _imports(tree: ast.AST, path: str, files: set[str]
             ) -> tuple[set[str], set[str], dict[str, tuple[str, str | None]]]:
    """(project files, outside packages, local name -> (file, function or None for a module))."""
    inside: set[str] = set()
    outside: set[str] = set()
    names: dict[str, tuple[str, str | None]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                hit = _find_module(a.name, path, files)
                if hit:
                    inside.add(hit)
                    names[a.asname or a.name] = (hit, None)
                else:
                    outside.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                parents = PurePosixPath(path).parents
                if node.level > len(parents):
                    continue
                folder = str(parents[node.level - 1])
                prefix = "" if folder == "." else folder.replace("/", ".")
                module = ".".join(x for x in (prefix, module) if x)
            home = _find_module(module, path, files) if module else None
            found = home is not None
            for a in node.names:
                sub = _find_module(f"{module}.{a.name}" if module else a.name, path, files)
                if sub:
                    inside.add(sub)
                    names[a.asname or a.name] = (sub, None)
                    found = True
                elif home:
                    inside.add(home)
                    names[a.asname or a.name] = (home, a.name)
            if not found and not node.level and module:
                outside.add(module.split(".")[0])
    inside.discard(path)
    return inside, outside, names


def _route(fn: Func) -> str | None:
    for d in fn.decorator_list:
        if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                and d.func.attr in ROUTE_METHODS and d.args
                and isinstance(d.args[0], ast.Constant) and isinstance(d.args[0].value, str)
                and d.args[0].value.startswith("/")):
            method = "" if d.func.attr == "route" else d.func.attr.upper() + " "
            return method + d.args[0].value
    return None


def _functions(tree: ast.Module) -> list[tuple[str, str, Func]]:
    """(name, class or "", node) for top-level functions and methods."""
    out = []
    for node in tree.body:
        if isinstance(node, Func):
            out.append((node.name, "", node))
        elif isinstance(node, ast.ClassDef):
            out += [(f"{node.name}.{m.name}", node.name, m) for m in node.body
                    if isinstance(m, Func)]
    return out


def _calls(fn: Func, cls: str, path: str, own: set[str],
           names: dict[str, tuple[str, str | None]]) -> list[list[str]]:
    """[[file, function], ...] this function calls, in the order it calls them."""
    out: dict[tuple[str, str], int] = {}
    nodes = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
    for call in sorted(nodes, key=lambda n: (n.lineno, n.col_offset)):
        f = call.func
        target = None
        if isinstance(f, ast.Name):
            if f.id in own:
                target = (path, f.id)
            elif names.get(f.id, ("", None))[1]:
                target = names[f.id]
        elif isinstance(f, ast.Attribute):
            owner = ast.unparse(f.value)
            if owner in ("self", "cls") and f"{cls}.{f.attr}" in own:
                target = (path, f"{cls}.{f.attr}")
            elif owner in names and names[owner][1] is None:
                target = (names[owner][0], f.attr)
        if target:
            out.setdefault(target, call.lineno)
    return [list(t) for t in out]


def build_map(sources: dict[str, str]) -> dict:
    """{"files": [...], "edges": [[importer, imported]], "external": [...]} for a project."""
    trees: dict[str, ast.Module] = {}
    broken: list[str] = []
    paths = sorted(sources)[:MAX_FILES]
    for path in paths:
        if not path.endswith(".py"):
            continue
        try:
            trees[path] = ast.parse(sources[path])
        except (SyntaxError, ValueError, RecursionError):
            broken.append(path)
    known = set(trees) | set(broken)
    pages = {p: sources[p] for p in paths if is_js(p) or p.endswith((".vue", ".svelte"))}
    files, edges = [], []
    used_by: dict[str, list[str]] = {}
    uses: Counter = Counter()
    for path, tree in trees.items():
        inside, outside, names = _imports(tree, path, known)
        functions = _functions(tree)
        own = {name for name, _, _ in functions}
        shown = sorted(SHOWN_STDLIB.get(x, x) for x in outside
                       if x in SHOWN_STDLIB or x not in sys.stdlib_module_names)
        for x in shown:
            uses[x] += 1
            used_by.setdefault(x, []).append(path)
        files.append({
            "path": path,
            "lines": len(sources[path].splitlines()),
            "uses": shown,
            "functions": [{
                "name": name,
                "line": min([fn.lineno, *(d.lineno for d in fn.decorator_list)]),
                "end": fn.end_lineno,
                "route": _route(fn),
                "calls": _calls(fn, cls, path, own, names),
            } for name, cls, fn in functions],
        })
        edges += [[path, x] for x in sorted(inside)]
    for path, f in read_js(pages, set(pages)).items():
        shown = sorted(f["outside"])
        for x in shown:
            uses[x] += 1
            used_by.setdefault(x, []).append(path)
        files.append({"path": path, "lines": len(sources[path].splitlines()), "uses": shown,
                      "functions": f["functions"]})
        edges += [[path, x] for x in sorted(f["inside"])]
    files += [{"path": p, "lines": len(sources[p].splitlines()), "uses": [], "functions": []}
              for p in paths if not p.endswith(".py") and p not in pages]
    files += [{"path": p, "lines": len(sources[p].splitlines()), "uses": [], "functions": [],
               "unreadable": True} for p in broken]
    # A call is only real if the function exists; a class or a constant can share the syntax.
    exists = {(f["path"], fn["name"]) for f in files for fn in f["functions"]}
    for f in files:
        for fn in f["functions"]:
            fn["calls"] = [c for c in fn["calls"]
                           if tuple(c) in exists and c != [f["path"], fn["name"]]]
    # An empty __init__.py says nothing about the architecture.
    linked = {p for e in edges for p in e}
    files = [f for f in files if f["path"] in linked or f["functions"] or f["lines"] > 3]
    return {"files": files, "edges": edges,
            "external": [{"name": n, "used_by": used_by[n]}
                         for n, _ in uses.most_common(MAX_EXTERNAL)]}
