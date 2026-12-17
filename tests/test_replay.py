import asyncio
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

from antibody import evidence
from antibody.heal import Antibody
from antibody.inject import build_deploy, list_features
from antibody.llm import FakeLLM

ROOT = Path(__file__).resolve().parent.parent


def _make_evidence(tmp: Path) -> Path:
    seed = 1
    rng = random.Random(seed)
    feature = rng.choice(list_features(ROOT / "deploys"))
    preview = asyncio.run(build_deploy(ROOT, feature, rng))
    inverse = json.dumps({"edits": [{
        "path": preview.mutant.path,
        "old": preview.mutant.edit.new,
        "new": preview.mutant.edit.old,
    }]})
    llm = FakeLLM(["not json", inverse])
    ab = Antibody(ROOT, "fake-model", 2, llm=llm, incidents_dir=tmp / "incidents")

    async def go():
        await ab.up()
        try:
            return await ab.break_once(random.Random(seed))
        finally:
            await ab.close()

    asyncio.run(go())
    return next((tmp / "incidents").glob("*.json"))


@pytest.fixture(scope="module")
def evidence_file(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ev")
    old = os.environ.pop("ANTHROPIC_API_KEY", None)
    try:
        return _make_evidence(tmp)
    finally:
        if old is not None:
            os.environ["ANTHROPIC_API_KEY"] = old


def test_replay_matches_saved_evidence(evidence_file):
    res = evidence.replay(evidence_file, base=ROOT)
    assert res["matches"] is True
    assert res["gates"] == res["saved_gates"]
    assert res["gates"] == {"V1": True, "V2": True, "V3": True, "V4": True, "V5": True}


def test_replay_does_not_import_llm(evidence_file):
    code = (
        "import sys\n"
        "from antibody import evidence\n"
        f"r = evidence.replay({str(evidence_file)!r}, base={str(ROOT)!r})\n"
        "print('llm_imported', 'antibody.llm' in sys.modules)\n"
        "print('matches', r['matches'])\n"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                       text=True, timeout=90)
    assert r.returncode == 0, r.stderr
    assert "llm_imported False" in r.stdout
    assert "matches True" in r.stdout
