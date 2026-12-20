import asyncio
import random
import time
from pathlib import Path

import antibody.inject as inject_mod
from antibody.inject import build_deploy
from antibody.mutate import make_mutant as real_make_mutant
from antibody.runner import AppProcess
from antibody.traffic import run_all_once
from antibody.types import Edit, Mutant

ROOT = Path(__file__).resolve().parent.parent


def test_build_deploy_mutant_breaks_traffic(tmp_path):
    deploy = asyncio.run(build_deploy(ROOT, "gift_cards", random.Random(1)))
    proc = AppProcess(deploy.version_dir, 18196, tmp_path / "shop.db")

    async def go():
        await proc.start()
        try:
            return await run_all_once("http://127.0.0.1:18196", seed=5)
        finally:
            await proc.stop()

    samples = asyncio.run(go())
    assert any(not s.ok for s in samples)


def test_invisible_mutant_discarded(monkeypatch):
    noop = Mutant(
        path="shop/pricing.py", line=1, operator="noop",
        before="def line_cents", after="def line_cents",
        edit=Edit("shop/pricing.py", "def line_cents", "def line_cents"),
    )
    calls = {"n": 0}

    def fake_make_mutant(root, rng):
        calls["n"] += 1
        if calls["n"] == 1:
            return noop
        return real_make_mutant(root, rng)

    monkeypatch.setattr(inject_mod, "make_mutant", fake_make_mutant)
    deploy = asyncio.run(build_deploy(ROOT, "wishlist", random.Random(3)))
    assert calls["n"] >= 2
    assert deploy.mutant.operator != "noop"
    assert deploy.mutant.edit.old != deploy.mutant.edit.new
