import asyncio
import json
import time
from pathlib import Path

from antibody.runner import AppProcess
from antibody.traffic import JOURNEYS, run_all_once, run_journey
from antibody.types import Edit
from antibody.versions import make_version

ROOT = Path(__file__).resolve().parent.parent


def _all_feature_edits() -> list[Edit]:
    edits: list[Edit] = []
    for p in sorted((ROOT / "deploys").glob("*.json")):
        edits += [Edit(**e) for e in json.loads(p.read_text())["edits"]]
    return edits


def test_all_journeys_pass_on_healthy_app(tmp_path):
    version = make_version(ROOT, _all_feature_edits(), f"traffic-healthy-{time.time_ns()}")
    proc = AppProcess(version, 18197, tmp_path / "shop.db")

    async def go():
        await proc.start()
        try:
            samples = await run_all_once("http://127.0.0.1:18197", seed=1)
        finally:
            await proc.stop()
        return samples

    samples = asyncio.run(go())
    assert samples
    bad = [s for s in samples if not s.ok]
    assert not bad, bad
    assert set(s.journey for s in samples) == set(JOURNEYS)


def test_wrong_tax_detected(tmp_path):
    edit = Edit("shop/pricing.py", "(amount * 8 + 50) // 100", "(amount * 8) // 100")
    version = make_version(ROOT, [edit], f"traffic-tax-{time.time_ns()}")
    proc = AppProcess(version, 18198, tmp_path / "shop.db")

    async def go():
        await proc.start()
        try:
            return await run_all_once("http://127.0.0.1:18198", seed=1)
        finally:
            await proc.stop()

    samples = asyncio.run(go())
    assert any(s.invariant == "tax" and not s.ok for s in samples)


def test_connection_error_is_failed_sample():
    samples = asyncio.run(run_all_once("http://127.0.0.1:18199", seed=1))
    assert samples
    assert any(s.status == 0 and not s.ok for s in samples)
    assert not any(s.ok for s in samples if s.invariant == "status" and s.status == 0)
