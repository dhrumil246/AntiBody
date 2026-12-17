import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from antibody.edits import apply_edits
from antibody.types import Edit

ROOT = Path(__file__).resolve().parent.parent
DEPLOYS = sorted((ROOT / "deploys").glob("*.json"))


def _deploy(path):
    data = json.loads(path.read_text())
    return data, [Edit(**e) for e in data["edits"]]


@pytest.mark.parametrize("deploy_path", DEPLOYS, ids=[p.stem for p in DEPLOYS])
def test_each_deploy_applies_to_base_and_passes_its_feature_tests(deploy_path, tmp_path):
    data, edits = _deploy(deploy_path)
    version = tmp_path / "version"
    shutil.copytree(ROOT / "shop", version / "shop")
    apply_edits(version, edits)
    env = dict(os.environ, SHOP_DIR=str(version))
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q",
         str(ROOT / "shop_tests/public"), str(ROOT / "shop_tests/features" / data["feature"])],
        env=env, capture_output=True, text=True, timeout=30,
    )
    assert r.returncode == 0, r.stdout + r.stderr
