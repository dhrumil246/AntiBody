import difflib
import json
from pathlib import Path, PurePosixPath

from antibody.types import Edit


class EditError(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


def parse_edits(text: str) -> list[Edit]:
    dec = json.JSONDecoder()
    obj = None
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            cand, _ = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            continue
        if isinstance(cand, dict):
            obj = cand
            break
    if obj is None or not isinstance(obj.get("edits"), list):
        raise EditError("bad_format", "no edits object")
    edits = []
    for e in obj["edits"]:
        if not isinstance(e, dict):
            raise EditError("bad_format", "edit is not an object")
        vals = [e.get(k) for k in ("path", "old", "new")]
        if not all(isinstance(v, str) for v in vals) or not vals[0] or not vals[1]:
            raise EditError("bad_format", "edit needs string path, old, new")
        edits.append(Edit(*vals))
    return edits


def _check_path(path: str, allowed_prefix: str) -> str:
    p = PurePosixPath(path)
    if p.is_absolute() or ".." in p.parts or "\\" in path:
        raise EditError("forbidden_path", path)
    norm = str(p)
    if not norm.startswith(allowed_prefix):
        raise EditError("forbidden_path", path)
    return norm


def apply_edits(root: Path, edits: list[Edit], allowed_prefix: str = "shop/") -> str:
    """Apply edits in memory, then write. Raises EditError without writing if any fails."""
    root = Path(root)
    originals: dict[str, str] = {}
    current: dict[str, str] = {}
    for edit in edits:
        norm = _check_path(edit.path, allowed_prefix)
        if norm not in current:
            fp = root / norm
            if not fp.is_file():
                raise EditError("old_not_found", f"{norm} does not exist")
            originals[norm] = current[norm] = fp.read_text(encoding="utf-8")
        text = current[norm]
        n = text.count(edit.old)
        if n == 0:
            raise EditError("old_not_found", edit.old[:80])
        if n > 1:
            raise EditError("old_not_unique", edit.old[:80])
        current[norm] = text.replace(edit.old, edit.new, 1)

    diff_parts = []
    for norm, new_text in current.items():
        old_text = originals[norm]
        if old_text == new_text:
            continue
        (root / norm).write_text(new_text, encoding="utf-8")
        diff_parts.append("".join(difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=f"a/{norm}", tofile=f"b/{norm}",
        )))
    return "".join(diff_parts)
