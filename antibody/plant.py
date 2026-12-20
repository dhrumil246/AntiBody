"""Plant-a-bug: the bugs a viewer can plant in a feature deploy, and the edit for each.

Code builds every edit. A menu choice reuses the mutation engine's sites; a custom line is
compiled before it is accepted. Whether live traffic notices the bug is checked later, in
inject.build_planted_deploy, exactly like a random mutant.
"""
from pathlib import Path

from antibody.edits import EditError
from antibody.inject import load_feature
from antibody.mutate import _unique_edit, apply_site, find_sites
from antibody.types import Edit

OP_LABELS = {
    "flip_compare": "Flip a comparison",
    "swap_arith": "Swap an arithmetic operator",
    "off_by_one": "Off by one",
    "delete_stmt": "Delete this statement",
    "drop_none_check": "Invert a None check",
    "return_none": "Return None",
    "status_code": "Wrong HTTP status",
    "sql_clause": "Drop the SQL WHERE clause",
    "custom": "Hand-written edit",
}

# db.py builds the schema and seeds rows; a bug there breaks startup rather than behaviour.
PLANTABLE = ("shop/app.py", "shop/pricing.py")
MAX_CUSTOM_CHARS = 600


class PlantError(Exception):
    pass


def base_sources(base: Path) -> dict[str, str]:
    shop = Path(base) / "shop"
    return {f"shop/{p.name}": p.read_text(encoding="utf-8")
            for p in sorted(shop.glob("*.py")) if p.name != "__init__.py"}


def apply_in_memory(files: dict[str, str], edits: list[Edit]) -> dict[str, str]:
    out = dict(files)
    for e in edits:
        text = out.get(e.path)
        if text is None:
            raise EditError("old_not_found", f"{e.path} does not exist")
        n = text.count(e.old)
        if n != 1:
            raise EditError("old_not_found" if n == 0 else "old_not_unique", e.old[:80])
        out[e.path] = text.replace(e.old, e.new, 1)
    return out


def feature_sources(base: Path, feature: str) -> tuple[str, dict[str, str]]:
    title, edits = load_feature(feature, Path(base) / "deploys")
    return title, apply_in_memory(base_sources(base), edits)


def changed_lines(old_src: str, new_src: str) -> tuple[int, str, str]:
    """(first changed 1-based line, old text of the changed lines, new text of them)."""
    a = old_src.splitlines(keepends=True)
    b = new_src.splitlines(keepends=True)
    p = 0
    while p < len(a) and p < len(b) and a[p] == b[p]:
        p += 1
    s = 0
    while s < len(a) - p and s < len(b) - p and a[-1 - s] == b[-1 - s]:
        s += 1
    return p + 1, "".join(a[p:len(a) - s]).rstrip("\n"), "".join(b[p:len(b) - s]).rstrip("\n")


def _site_id(path: str, start: int, op: str) -> str:
    return f"{path}:{start}:{op}"


def _sites(files: dict[str, str]):
    for path in PLANTABLE:
        src = files.get(path)
        if src is None:
            continue
        for site in find_sites(src, path):
            new_src = apply_site(src, site)
            try:
                compile(new_src, path, "exec")
            except SyntaxError:
                continue
            edit = _unique_edit(path, src, new_src, site.start, site.end)
            if edit is None:
                continue
            yield path, src, new_src, site, edit


def menu(base: Path, feature: str) -> dict:
    title, files = feature_sources(base, feature)
    _, edits = load_feature(feature, Path(base) / "deploys")
    feature_lines: dict[str, list[list[int]]] = {}
    for e in edits:
        text = files.get(e.path, "")
        at = text.find(e.new)
        if at >= 0:
            first = text[:at].count("\n") + 1
            feature_lines.setdefault(e.path, []).append([first, first + e.new.count("\n")])
    sites = []
    for path, src, new_src, site, _ in _sites(files):
        line, before, after = changed_lines(src, new_src)
        sites.append({"id": _site_id(path, site.start, site.op), "path": path, "line": line,
                      "op": site.op, "label": OP_LABELS[site.op], "before": before, "after": after})
    return {"feature": feature, "title": title, "files": files, "sites": sites,
            "feature_lines": feature_lines, "plantable": list(PLANTABLE)}


def site_edit(base: Path, feature: str, site_id: str) -> tuple[Edit, str]:
    _, files = feature_sources(base, feature)
    for path, _, _, site, edit in _sites(files):
        if _site_id(path, site.start, site.op) == site_id:
            return edit, site.op
    raise PlantError("That bug is no longer on the menu: reload the code and pick again.")


def custom_edit(base: Path, feature: str, path: str, line: int, text: str) -> Edit:
    _, files = feature_sources(base, feature)
    if path not in PLANTABLE or path not in files:
        raise PlantError(f"You can plant bugs in {', '.join(PLANTABLE)} only.")
    if len(text) > MAX_CUSTOM_CHARS:
        raise PlantError(f"Keep the edit under {MAX_CUSTOM_CHARS} characters.")
    src = files[path]
    lines = src.splitlines(keepends=True)
    if not 1 <= line <= len(lines):
        raise PlantError(f"Line {line} is outside {path}.")
    new_line = text.replace("\r\n", "\n").rstrip("\n") + "\n"
    new_src = "".join(lines[:line - 1]) + new_line + "".join(lines[line:])
    if new_src == src:
        raise PlantError("That line is unchanged: edit it to plant a bug.")
    try:
        compile(new_src, path, "exec")
    except SyntaxError as e:
        raise PlantError(f"That edit does not compile: {e.msg} (line {e.lineno}).") from None
    start = sum(len(x) for x in lines[:line - 1])
    edit = _unique_edit(path, src, new_src, start, start + len(lines[line - 1]))
    if edit is None:
        raise PlantError("Could not build a unique edit for that line.")
    return edit
