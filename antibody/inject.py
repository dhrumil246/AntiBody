"""Build a deploy = legitimate feature + one random, traffic-visible mutant."""
import json
import random
from pathlib import Path

from antibody import settings
from antibody.edits import apply_edits
from antibody.mutate import make_mutant
from antibody.runner import AppProcess, StartupError
from antibody.traffic import run_all_once
from antibody.types import Deploy, Edit, Mutant
from antibody.versions import make_version

DEPLOYS_DIR = Path("deploys")
SCRATCH_PORT = settings.SHOP_PORT + 3


class NoVisibleMutant(Exception):
    pass


def load_feature(feature: str, deploys_dir: Path = DEPLOYS_DIR) -> tuple[str, list[Edit]]:
    data = json.loads((Path(deploys_dir) / f"{feature}.json").read_text(encoding="utf-8"))
    return data["title"], [Edit(**e) for e in data["edits"]]


def list_features(deploys_dir: Path = DEPLOYS_DIR) -> list[str]:
    return sorted(p.stem for p in Path(deploys_dir).glob("*.json"))


async def build_deploy(base: Path, feature: str, rng: random.Random,
                       max_tries: int = 12) -> Deploy:
    """Apply the feature, then keep the first mutant that breaks live traffic.

    Held-out and feature tests are never run here, so they stay a hidden check.
    """
    title, feature_edits = load_feature(feature, Path(base) / "deploys")
    deploy_id = f"{feature}-{rng.randrange(1 << 32):08x}"
    feature_root = make_version(base, feature_edits, f"feature-{deploy_id}")
    for attempt in range(max_tries):
        mutant = make_mutant(feature_root, rng)
        try:
            scratch = make_version(feature_root, [mutant.edit], f"inject-{deploy_id}-{attempt}")
        except Exception:
            continue
        db = scratch / "scratch.db"
        proc = AppProcess(scratch, SCRATCH_PORT, db)
        try:
            await proc.start()
        except StartupError:
            return Deploy(id=deploy_id, feature=feature, feature_edits=feature_edits,
                          mutant=mutant, version_dir=scratch)
        try:
            seed = rng.randrange(1 << 31)
            samples = await run_all_once(f"http://127.0.0.1:{SCRATCH_PORT}", seed=seed)
            if any(not s.ok for s in samples):
                return Deploy(id=deploy_id, feature=feature, feature_edits=feature_edits,
                              mutant=mutant, version_dir=scratch)
        finally:
            await proc.stop()
    raise NoVisibleMutant(f"{feature}: no traffic-visible mutant in {max_tries} tries")


async def build_planted_deploy(base: Path, feature: str, edit: Edit, operator: str,
                               rng: random.Random, seeds: int = 3) -> Deploy:
    """Apply the feature plus a viewer-planted edit; keep it only if live traffic notices.

    A bug users can't see is rejected, and held-out or feature tests are never consulted.
    Every seeded pass must fail: a bug that only shows up now and then (say, one rating out
    of five) would never reach the detector's three failures a second, and the heal would
    time out after the bug was already live.
    """
    title, feature_edits = load_feature(feature, Path(base) / "deploys")
    deploy_id = f"{feature}-planted-{rng.randrange(1 << 32):08x}"
    feature_root = make_version(base, feature_edits, f"feature-{deploy_id}")
    src = (feature_root / edit.path).read_text(encoding="utf-8")
    scratch = make_version(feature_root, [edit], f"inject-{deploy_id}")
    # first line where the planted text differs from the original
    old_lines, new_lines = edit.old.splitlines(), edit.new.splitlines()
    skip = next((i for i, (a, b) in enumerate(zip(old_lines, new_lines)) if a != b),
                min(len(old_lines), len(new_lines)))
    line = src[:src.find(edit.old)].count("\n") + 1 + skip
    mutant = Mutant(path=edit.path, line=line, operator=operator, before=edit.old,
                    after=edit.new, edit=edit, planted=True)
    deploy = Deploy(id=deploy_id, feature=feature, feature_edits=feature_edits,
                    mutant=mutant, version_dir=scratch)
    proc = AppProcess(scratch, SCRATCH_PORT, scratch / "scratch.db")
    try:
        await proc.start()
    except StartupError:
        return deploy  # the app crashes on boot: every request fails, which traffic sees
    try:
        seen = 0
        for _ in range(seeds):
            samples = await run_all_once(f"http://127.0.0.1:{SCRATCH_PORT}",
                                         seed=rng.randrange(1 << 31))
            seen += any(not s.ok for s in samples)
    finally:
        await proc.stop()
    if seen == seeds:
        return deploy
    if seen:
        raise NoVisibleMutant(
            f"Live traffic only sometimes notices that bug in {title}: customer journeys failed "
            f"in {seen} of {seeds} trial runs, too rarely to trip the detector. Pick a line that "
            "every checkout, cart or feature request goes through.")
    raise NoVisibleMutant(
        f"Live traffic didn't notice that bug in {title}: no customer journey fails on it. "
        "Antibody heals bugs users can see. Try a line on a checkout, cart or feature path.")
