import re
import shutil
from pathlib import Path

from antibody.edits import apply_edits
from antibody.types import Edit

VERSIONS_DIR = Path("runs/tmp/versions")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def make_version(base: Path, edits: list[Edit], name: str) -> Path:
    """Copy base/shop into runs/tmp/versions/<name>/shop, apply edits, return the version root."""
    if not _SAFE_NAME.match(name) or name in (".", ".."):
        raise ValueError(f"unsafe version name: {name!r}")
    root = VERSIONS_DIR / name
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    shutil.copytree(Path(base) / "shop", root / "shop",
                    ignore=shutil.ignore_patterns("__pycache__"))
    if edits:
        apply_edits(root, edits)
    return root
