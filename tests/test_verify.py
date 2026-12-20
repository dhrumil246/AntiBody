import asyncio
import json
import random
import time
from pathlib import Path

from antibody.inject import load_feature
from antibody.runner import AppProcess
from antibody.traffic import run_all_once
from antibody.types import Candidate, Deploy, Edit, Incident, Mutant, Sample
from antibody.verify import gauntlet, first_passing, stop_app
from antibody.versions import make_version

ROOT = Path(__file__).resolve().parent.parent

TAX_EDIT = Edit("shop/pricing.py", "(amount * 8 + 50) // 100", "(amount * 8) // 100")
TAX_FIX = Edit("shop/pricing.py", "(amount * 8) // 100", "(amount * 8 + 50) // 100")


def _deploy(feature: str, mutant_edit: Edit) -> Deploy:
    _, feature_edits = load_feature(feature)
    version = make_version(ROOT, feature_edits + [mutant_edit], f"verify-case-{time.time_ns()}")
    mutant = Mutant(path=mutant_edit.path, line=1, operator="swap_arith",
                    before=mutant_edit.old, after=mutant_edit.new, edit=mutant_edit)
    return Deploy(id="d-test", feature=feature, feature_edits=feature_edits,
                  mutant=mutant, version_dir=version)


async def _incident_for(deploy: Deploy, tmp_path: Path, port: int = 18160) -> Incident:
    proc = AppProcess(deploy.version_dir, port, tmp_path / "inc.db")
    await proc.start()
    try:
        samples = await run_all_once(f"http://127.0.0.1:{port}", seed=1)
    finally:
        await proc.stop()
    failed = [s for s in samples if not s.ok]
    assert failed
    return Incident(id="inc-test", deploy_id=deploy.id, detected_at=0.0,
                    samples=failed, log_tail="")


def _cand(agent: str, edits: list[Edit], error: str | None = None) -> Candidate:
    return Candidate(agent=agent, model="fake", edits=edits, started=0.0, finished=0.1,
                     tokens=10, error=error)


def test_true_fix_passes_all_gates(tmp_path):
    deploy = _deploy("wishlist", TAX_EDIT)
    incident = asyncio.run(_incident_for(deploy, tmp_path))
    cand = _cand("agent-1", [TAX_FIX])
    rep = asyncio.run(gauntlet(deploy.version_dir, deploy, incident, cand, 18151, keep_on_pass=False))
    print(f"\ngauntlet wall time: {rep.ms} ms")
    assert rep.passed, rep.reasons
    assert rep.gates == {"V1": True, "V2": True, "V3": True, "V4": True, "V5": True}


def test_test_file_edit_forbidden(tmp_path):
    deploy = _deploy("wishlist", TAX_EDIT)
    incident = asyncio.run(_incident_for(deploy, tmp_path))
    cand = _cand("agent-1", [Edit("shop_tests/public/test_shop.py", "assert r.status_code == 200",
                                  "assert True")])
    rep = asyncio.run(gauntlet(deploy.version_dir, deploy, incident, cand, 18152, keep_on_pass=False))
    assert not rep.passed
    assert rep.reasons["V1"] == "forbidden_path"
    assert not any(rep.gates.values())


def test_bad_json_candidate_fails_v1_and_others_continue(tmp_path):
    deploy = _deploy("wishlist", TAX_EDIT)
    incident = asyncio.run(_incident_for(deploy, tmp_path))
    bad = _cand("agent-1", [], error="bad_format")
    good = _cand("agent-2", [TAX_FIX])

    async def gen():
        yield bad
        yield good

    async def go():
        winner, reports, port = await first_passing(deploy.version_dir, deploy, incident, gen())
        try:
            assert winner is not None and winner.agent == "agent-2"
            bad_rep = next(r for r in reports if r.agent == "agent-1")
            assert not bad_rep.passed and bad_rep.reasons["V1"] == "bad_format"
            assert any(r.agent == "agent-2" and r.passed for r in reports)
        finally:
            await stop_app(port)

    asyncio.run(go())


def test_rollback_style_patch_fails_v4(tmp_path):
    deploy = _deploy("wishlist", TAX_EDIT)
    incident = asyncio.run(_incident_for(deploy, tmp_path))
    _, feature_edits = load_feature("wishlist")
    added = feature_edits[0].new
    route_block = added[:added.index("# @anchor:routes")]
    cand = _cand("agent-1", [TAX_FIX, Edit("shop/app.py", route_block, "")])
    rep = asyncio.run(gauntlet(deploy.version_dir, deploy, incident, cand, 18153, keep_on_pass=False))
    assert not rep.passed
    assert rep.gates["V1"] and rep.gates["V2"] and rep.gates["V3"]
    assert not rep.gates["V4"]


def _seed_for_28997_cart() -> int:
    for seed in range(1, 5000):
        rng = random.Random(f"{seed}:cart_totals")
        picked = rng.sample(range(12), 2)
        qtys = [rng.randint(1, 2) for _ in picked]
        if sorted(picked) == [0, 10]:
            q = dict(zip(picked, qtys))
            if q[0] == 2 and q[10] == 1:
                return seed
    raise AssertionError("no seed found")


def test_overfit_patch_fails_v5(tmp_path):
    deploy = _deploy("wishlist", TAX_EDIT)
    seed = _seed_for_28997_cart()
    sample = Sample(journey="cart_totals", method="GET", path="/cart/1", body=None, status=200,
                    response="{}", invariant="tax", ok=False, detail="expected 2088", seed=seed)
    incident = Incident(id="inc-overfit", deploy_id=deploy.id, detected_at=0.0,
                        samples=[sample], log_tail="")
    overfit = Edit(
        "shop/pricing.py",
        "    return (amount * 8) // 100",
        "    if amount == 26098:\n        return 2088\n    return (amount * 8) // 100",
    )
    cand = _cand("agent-1", [overfit])
    rep = asyncio.run(gauntlet(deploy.version_dir, deploy, incident, cand, 18154, keep_on_pass=False))
    assert not rep.passed
    assert rep.gates["V1"] and rep.gates["V2"] and rep.gates["V3"] and rep.gates["V4"]
    assert not rep.gates["V5"]


def test_second_incident_skips_the_port_the_last_winner_serves(tmp_path):
    """After a heal the winner keeps serving from a verifier port; the next swarm must not collide."""
    deploy = _deploy("wishlist", TAX_EDIT)
    incident = asyncio.run(_incident_for(deploy, tmp_path))

    async def gen():
        for i in range(4):
            yield _cand(f"agent-{i + 1}", [Edit("shop/pricing.py", "no such text", "x")])
        yield _cand("agent-5", [TAX_FIX])

    async def go():
        live = AppProcess(deploy.version_dir, 18110, tmp_path / "live.db")
        await live.start()
        from antibody import verify
        verify._PROCS[18110] = live  # what a previous heal leaves behind
        winner, reports, port = None, [], 0
        try:
            winner, reports, port = await first_passing(deploy.version_dir, deploy, incident, gen())
            assert winner is not None and winner.agent == "agent-5"
            assert port != 18110
            assert not any(r.reasons.get("V1") == "port_in_use" for r in reports)
        finally:
            if port:
                await stop_app(port)
            await stop_app(18110)

    asyncio.run(go())
