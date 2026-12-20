"""Imports, functions and calls of JavaScript and TypeScript files, for the architecture diagram.

There is no JS parser in Python, so this reads the code with patterns after blanking comments and
strings. It finds what stands at the top level of a file, and leaves out what it is not sure of.
"""
import re
from pathlib import PurePosixPath

ENDINGS = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts", ".vue", ".svelte",
           "/index.ts", "/index.tsx", "/index.js", "/index.jsx")
BUILTIN = {"fs", "path", "http", "https", "os", "url", "util", "crypto", "events", "stream", "net",
           "child_process", "assert", "buffer", "querystring", "zlib", "readline", "process",
           "timers", "worker_threads", "test"}
NOT_CALLS = {"if", "for", "while", "switch", "catch", "return", "function", "typeof", "await",
             "constructor", "super", "import", "require"}
FROM = re.compile(r"""\b(?:import|export)\b([^;"'`()]*?)\bfrom\s*["']([^"'\n]+)["']""")
BARE = re.compile(r"""(?:\bimport\s*\(?\s*|\brequire\s*\(\s*)["']([^"'\n]+)["']""")
REQUIRE = re.compile(r"""\b(?:const|let|var)\s+(\{[^}]*\}|\w+)\s*=\s*require\(\s*["']([^"'\n]+)["']""")
DECLARED = re.compile(
    r"^(?:export\s+)?(?:default\s+)?(?:(?:async\s+)?function\s*\*?\s*(?P<fn>[\w$]+)"
    r"|(?:const|let|var)\s+(?P<var>[\w$]+)\b[^=\n]*=(?!=)"
    r"|(?:abstract\s+)?class\s+(?P<cls>[\w$]+))")
METHOD = re.compile(r"^\s+(?:(?:public|private|protected|static|async|override|get|set)\s+)*"
                    r"(#?[\w$]+)\s*(?:<[^>()]*>)?\(")
ROUTE = re.compile(r"""^(?:app|router|server|api|fastify)\.(get|post|put|patch|delete)\(\s*["'`](/[^"'`\n]*)""")


def blank(src: str) -> tuple[str, str]:
    """(without comments, without comments and strings), both with every position unchanged."""
    no_comments, code = list(src), list(src)
    i, n = 0, len(src)

    def wipe(target: list[str], a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if src[k] != "\n":
                target[k] = " "

    while i < n:
        two = src[i:i + 2]
        c = src[i]
        if two == "//" and (i == 0 or src[i - 1] != ":"):
            end = src.find("\n", i)
            end = n if end < 0 else end
        elif two == "/*":
            end = src.find("*/", i + 2)
            end = n if end < 0 else end + 2
        elif c in "\"'`":
            end = i + 1
            while end < n and src[end] != c and (c == "`" or src[end] != "\n"):
                end += 2 if src[end] == "\\" else 1
            # A quote with no partner on its line is an apostrophe in page text.
            if c != "`" and (end >= n or src[end] != c):
                i += 1
                continue
            wipe(code, i + 1, end)
            i = end + 1
            continue
        else:
            i += 1
            continue
        wipe(no_comments, i, end)
        wipe(code, i, end)
        i = end
    return "".join(no_comments), "".join(code)


def resolve(spec: str, importer: str, files: set[str]) -> str | None:
    """The project file an import points to."""
    folder = PurePosixPath(importer).parent
    if spec.startswith("."):
        starts = [folder]
    elif spec.startswith(("@/", "~/")):  # the usual short name for the source folder
        spec = spec[2:]
        starts = [p / s for p in (folder, *folder.parents) for s in ("", "src")]
    else:
        return None
    for start in starts:
        parts: list[str] = []
        for part in (*start.parts, *spec.split("/")):
            if part == "..":
                if not parts:
                    break
                parts.pop()
            elif part not in ("", "."):
                parts.append(part)
        else:
            base = "/".join(parts)
            # TypeScript may write "./x.js" for the file x.ts
            for b in (base, re.sub(r"\.(m|c)?jsx?$", "", base)):
                for e in ENDINGS:
                    if b + e in files:
                        return b + e
    return None


def _package(spec: str) -> str | None:
    if spec.startswith(("node:", ".", "/", "@/", "~/", "virtual:", "http")):
        return None
    name = "/".join(spec.split("/")[:2 if spec.startswith("@") else 1])
    return None if name in BUILTIN else name


def _names(clause: str) -> dict[str, str]:
    """{local name: exported name}; "*" for the whole file."""
    out = {}
    clause = re.sub(r"^\s*type\b", "", clause)
    for part in "".join(re.findall(r"\{([^}]*)\}", clause)).split(","):
        words = re.sub(r"^\s*type\s+", "", part).replace(":", " as ").split()
        if words:
            out[words[-1]] = words[0]
    rest = re.sub(r"\{[^}]*\}", "", clause)
    if star := re.search(r"\*\s*as\s+([\w$]+)", rest):
        out[star.group(1)] = "*"
    elif first := re.match(r"\s*([\w$]+)", rest):
        out[first.group(1)] = "default"
    return out


def _functions(text: str, code: str) -> list[dict]:
    """Top-level functions, components, methods and routes: name, line, end, route, body."""
    lines, raw = code.split("\n"), text.split("\n")
    depths, depth = [], 0
    for ln in lines:
        depths.append(depth)
        depth = max(0, depth + sum(ln.count(c) for c in "({[") - sum(ln.count(c) for c in ")}]"))
    tops = [i for i, ln in enumerate(lines) if depths[i] == 0 and re.match(r"[\w@$]", ln)]
    out = []

    def add(name: str, a: int, b: int, route: str | None = None, cls: str = "") -> None:
        while b > a and not lines[b].strip():
            b -= 1
        out.append({"name": name, "line": a + 1, "end": b + 1, "route": route, "cls": cls,
                    "body": "\n".join(lines[a:b + 1])})

    for k, a in enumerate(tops):
        b = (tops[k + 1] if k + 1 < len(tops) else len(lines)) - 1
        if m := ROUTE.match(raw[a]):
            route = f"{m.group(1).upper()} {m.group(2)}"
            add(route, a, b, route)
        elif m := DECLARED.match(lines[a]):
            body = "\n".join(lines[a:b + 1])
            if m.group("fn") or (m.group("var") and re.search(r"=>|\bfunction\b", body)
                                 and re.match(r"\s*(async\b|function\b|\(|<|[\w$]+\s*=>|[\w$.]+\s*[<(])",
                                              lines[a][m.end():] or "(")):
                add(m.group("fn") or m.group("var"), a, b)
            elif cls := m.group("cls"):
                starts = [(i, mm.group(1)) for i in range(a + 1, b + 1)
                          if depths[i] == depths[a] + 1 and (mm := METHOD.match(lines[i]))]
                for j, (i, name) in enumerate(starts):
                    add(f"{cls}.{name}", i, (starts[j + 1][0] if j + 1 < len(starts) else b) - 1,
                        cls=cls)
    return out


def read_js(sources: dict[str, str], known: set[str]) -> dict[str, dict]:
    """path -> {"inside", "outside", "functions"} in the shape build_map uses."""
    read = {}
    for path, src in sources.items():
        text, code = blank(src)
        names: dict[str, tuple[str, str]] = {}
        exports: dict[str, tuple[str, str]] = {}
        stars: list[str] = []
        inside, outside = set(), set()
        for m in [*FROM.finditer(text), *REQUIRE.finditer(text)]:
            home = resolve(m.group(2), path, known)
            if home is None:
                continue
            if m.group(0).startswith("export"):
                if "{" not in m.group(1) and " as " not in m.group(1):
                    stars.append(home)
                exports.update({a: (home, b) for a, b in _names(m.group(1)).items()})
            else:
                names.update({a: (home, b) for a, b in _names(m.group(1)).items()})
        for spec in [m.group(2) for m in FROM.finditer(text)] + BARE.findall(text):
            home = resolve(spec, path, known)
            if home:
                inside.add(home)
            elif package := _package(spec):
                outside.add(package)
        inside.discard(path)
        default = re.search(r"\bexport\s+default\s+(?:async\s+)?(?:function\s*\*?\s*|class\s+)?([\w$]+)", code)
        read[path] = {"inside": inside, "outside": outside, "functions": _functions(text, code),
                      "names": names, "exports": exports, "stars": stars,
                      "default": default.group(1) if default else None}

    def origin(path: str, name: str, hops: int = 0) -> tuple[str, str] | None:
        """Where a function really lives, through files that only pass it on."""
        f = read.get(path)
        if f is None or hops > 5:
            return None
        if name in f["exports"]:
            return origin(*f["exports"][name], hops + 1)
        if name == "default":
            name = f["default"] or ""
        if any(fn["name"] == name for fn in f["functions"]):
            return path, name
        for star in f["stars"]:
            if hit := origin(star, name, hops + 1):
                return hit
        return None

    for path, f in read.items():
        own = {fn["name"] for fn in f["functions"]}
        for fn in f["functions"]:
            calls: dict[tuple[str, str], None] = {}
            for m in re.finditer(r"(?:([\w$]+)\s*\??\.\s*)?([\w$]+)\s*(?:<[^<>()]*>)?\(|<([A-Z][\w$]*)",
                                 fn["body"]):
                owner, name = m.group(1), m.group(2) or m.group(3)
                hit = None
                if owner == "this" and f"{fn['cls']}.{name}" in own:
                    hit = (path, f"{fn['cls']}.{name}")
                elif owner and f["names"].get(owner, ("", ""))[1] == "*":
                    hit = origin(f["names"][owner][0], name)
                elif not owner and name not in NOT_CALLS:
                    if name in f["names"]:
                        hit = origin(*f["names"][name])
                    elif name in own:
                        hit = (path, name)
                if hit and hit != (path, fn["name"]):
                    calls[hit] = None
            fn["calls"] = [list(c) for c in calls]
    return {p: {"inside": f["inside"], "outside": f["outside"],
                "functions": [{k: fn[k] for k in ("name", "line", "end", "route", "calls")}
                              for fn in f["functions"]]} for p, f in read.items()}
