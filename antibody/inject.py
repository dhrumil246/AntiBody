"""Build a deploy = legitimate feature + one random, traffic-visible mutant."""
import json
import random
from pathlib import Path

from antibody.edits import apply_edits
from antibody.mutate import make_mutant
from antibody.runner import AppProcess, StartupError
from antibody.traffic import run_all_once
from antibody.types import Deploy, Edit
from antibody.versions import make_version

DEPLOYS_DIR = Path("deploys")
SCRATCH_PORT = 8103


class NoVisibleMutant(Exception):
    pass


def load_feature(feature: str, deploys_dir: Path = DEPLOYS_DIR) -> tuple[str, list[Edit]]:
    data = json.loads((Path(deploys_dir) / f"{feature}.json").read_text())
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
