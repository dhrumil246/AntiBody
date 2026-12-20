"""AST mutation operators. Model writes nothing here: code picks the site and writes the edit."""
import ast
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path

from antibody.types import Edit, Mutant

OPERATORS = ["flip_compare", "swap_arith", "off_by_one", "delete_stmt",
             "drop_none_check", "return_none", "status_code", "sql_clause"]

FLIP = {"Lt": ("<", "<="), "LtE": ("<=", "<"), "Gt": (">", ">="), "GtE": (">=", ">"),
        "Eq": ("==", "!="), "NotEq": ("!=", "==")}
ARITH = {"Add": ("+", "-"), "Sub": ("-", "+"), "Mult": ("*", "//"),
         "FloorDiv": ("//", "*"), "Mod": ("%", "*"), "Div": ("/", "*")}
STATUS_SWAP = {200: 500, 400: 200, 404: 200, 409: 200, 500: 200}
WHERE_RE = re.compile(r"\s+WHERE\s+.*?(?=(?:\s+ORDER BY|\s+GROUP BY|\s+LIMIT|$))", re.S | re.I)


@dataclass
class Site:
    op: str
    line: int
    col: int
    start: int
    end: int
    new_text: str


def _starts(src: str) -> list[int]:
    starts = [0]
    for line in src.splitlines(keepends=True):
        starts.append(starts[-1] + len(line))
    return starts


def _off(starts: list[int], lineno: int, col: int) -> int:
    return starts[lineno - 1] + col


def _span(starts, node):
    return _off(starts, node.lineno, node.col_offset), _off(starts, node.end_lineno, node.end_col_offset)


def _find_op(src, starts, left, right, old_text):
    a = _off(starts, left.end_lineno, left.end_col_offset)
    b = _off(starts, right.lineno, right.col_offset)
    gap = src[a:b]
    pos = gap.find(old_text)
    if pos < 0:
        return None
    return a + pos


def find_sites(src: str, path: str) -> list[Site]:
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    starts = _starts(src)
    sites: list[Site] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            prev = node.left
            for op, comp in zip(node.ops, node.comparators):
                name = type(op).__name__
                if name in FLIP:
                    old, new = FLIP[name]
                    pos = _find_op(src, starts, prev, comp, old)
                    if pos is not None:
                        sites.append(Site("flip_compare", node.lineno, node.col_offset,
                                          pos, pos + len(old), new))
                prev = comp
        elif isinstance(node, ast.BinOp):
            name = type(node.op).__name__
            if name in ARITH:
                old, new = ARITH[name]
                pos = _find_op(src, starts, node.left, node.right, old)
                if pos is not None:
                    sites.append(Site("swap_arith", node.lineno, node.col_offset,
                                      pos, pos + len(old), new))
        elif isinstance(node, ast.Constant) and isinstance(node.value, int) \
                and not isinstance(node.value, bool):
            s, e = _span(starts, node)
            sites.append(Site("off_by_one", node.lineno, node.col_offset, s, e,
                              str(node.value + 1)))
        elif isinstance(node, (ast.Expr, ast.Assign, ast.AugAssign, ast.Return, ast.Raise)):
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                    and isinstance(node.value.value, str):
                continue  # docstring
            line_start = starts[node.lineno - 1]
            line_end = starts[node.end_lineno] if node.end_lineno < len(starts) else len(src)
            s, e = _span(starts, node)
            before = src[line_start:s]
            after = src[e:line_end]
            if before.strip() == "" and (after.strip() == "" or after.strip().startswith("#")):
                indent = before
                sites.append(Site("delete_stmt", node.lineno, node.col_offset,
                                  line_start, line_end, indent + "pass\n"))
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and \
                isinstance(node.ops[0], (ast.Is, ast.IsNot)) and \
                isinstance(node.comparators[0], ast.Constant) and node.comparators[0].value is None:
            seg = ast.get_source_segment(src, node)
            if seg and "is not None" in seg:
                new_seg = seg.replace("is not None", "is None", 1)
            elif seg and "is None" in seg:
                new_seg = seg.replace("is None", "is not None", 1)
            else:
                new_seg = None
            if new_seg:
                s, e = _span(starts, node)
                sites.append(Site("drop_none_check", node.lineno, node.col_offset, s, e, new_seg))
        if isinstance(node, ast.Return) and node.value is not None and not (
                isinstance(node.value, ast.Constant) and node.value.value is None):
            s, e = _span(starts, node.value)
            sites.append(Site("return_none", node.value.lineno, node.value.col_offset, s, e, "None"))
        if isinstance(node, ast.Call):
            fn = node.func
            fname = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if fname == "HTTPException":
                code_node = next((k.value for k in node.keywords if k.arg == "status_code"), None)
                if code_node is None and node.args:
                    code_node = node.args[0]
                if isinstance(code_node, ast.Constant) and isinstance(code_node.value, int):
                    s, e = _span(starts, code_node)
                    sites.append(Site("status_code", code_node.lineno, code_node.col_offset,
                                      s, e, str(STATUS_SWAP.get(code_node.value, 200))))
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and " WHERE " in node.value.upper():
            val = node.value
            if val.lstrip().upper().startswith(("SELECT", "UPDATE", "DELETE")):
                new_val = WHERE_RE.sub("", val, count=1)
                if new_val != val:
                    s, e = _span(starts, node)
                    sites.append(Site("sql_clause", node.lineno, node.col_offset,
                                      s, e, json.dumps(new_val)))

    return sorted(sites, key=lambda x: (x.start, x.op))


def list_sites(src: str, path: str) -> list[tuple[str, int, int]]:
    return [(s.op, s.line, s.col) for s in find_sites(src, path)]


def apply_site(src: str, site: Site) -> str:
    return src[:site.start] + site.new_text + src[site.end:]


def _unique_edit(path: str, old_src: str, new_src: str, start: int, end: int) -> Edit | None:
    old_lines = old_src.splitlines(keepends=True)
    new_lines = new_src.splitlines(keepends=True)
    p = 0
    while p < len(old_lines) and p < len(new_lines) and old_lines[p] == new_lines[p]:
        p += 1
    s = 0
    while (s < len(old_lines) - p and s < len(new_lines) - p
           and old_lines[len(old_lines) - 1 - s] == new_lines[len(new_lines) - 1 - s]):
        s += 1
    for ctx in range(len(old_lines) + 1):
        a = max(0, p - ctx)
        old_snip = "".join(old_lines[a:len(old_lines) - s + ctx])
        new_snip = "".join(new_lines[a:len(new_lines) - s + ctx])
        if old_snip != new_snip and old_src.count(old_snip) == 1:
            return Edit(path, old_snip, new_snip)
    return None


def _candidate_files(root: Path) -> list[Path]:
    shop = Path(root) / "shop"
    return [p for p in sorted(shop.glob("*.py")) if p.name not in ("db.py", "__init__.py")]


def make_mutant(root: Path, rng: random.Random) -> Mutant:
    root = Path(root)
    pool: list[tuple[str, str, Site]] = []
    for fp in _candidate_files(root):
        rel = f"shop/{fp.name}"
        src = fp.read_text(encoding="utf-8")
        for s in find_sites(src, rel):
            pool.append((rel, src, s))
    if not pool:
        raise RuntimeError("no mutation sites")
    for _ in range(200):
        rel, src, site = rng.choice(pool)
        new_src = apply_site(src, site)
        try:
            compile(new_src, rel, "exec")
        except SyntaxError:
            continue
        edit = _unique_edit(rel, src, new_src, site.start, site.end)
        if edit is None:
            continue
        return Mutant(path=rel, line=site.line, operator=site.op,
                      before=edit.old, after=edit.new, edit=edit)
    raise RuntimeError("could not build a compiling mutant")
