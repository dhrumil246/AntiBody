import asyncio
import json
import random
from pathlib import Path

from antibody import evidence, postmortem
from antibody.heal import Antibody
from antibody.inject import build_deploy, list_features
from antibody.llm import FakeLLM

ROOT = Path(__file__).resolve().parent.parent


def test_heal_e2e_with_fake_llm(tmp_path, monkeypatch):
    monkeypatch.delenv("BACKUP_API_KEY", raising=False)
    seed = 1
    rng = random.Random(seed)
    feature = rng.choice(list_features(ROOT / "deploys"))
    preview = asyncio.run(build_deploy(ROOT, feature, rng))
    inverse = json.dumps({"edits": [{
        "path": preview.mutant.path,
        "old": preview.mutant.edit.new,
        "new": preview.mutant.edit.old,
    }]})
    llm = FakeLLM(["this is not json", inverse])
    ab = Antibody(ROOT, "fake-model", 2, llm=llm, incidents_dir=tmp_path / "incidents")

    async def go():
        await ab.up()
        try:
            return await ab.break_once(random.Random(seed))
        finally:
            await ab.close()

    res = asyncio.run(go())
    assert res.winner is not None and res.winner.agent == "agent-2"
    t = res.timings
    for key in ("inject", "detect", "first_candidate", "verified", "swapped"):
        assert key in t and t[key] >= 0
    assert t["inject"] <= t["detect"] <= t["first_candidate"] <= t["verified"] <= t["swapped"]
    assert res.failed_requests < res.total_requests
    assert any(r.agent == "agent-1" and r.reasons.get("V1") == "bad_format" for r in res.reports)

    files = list((tmp_path / "incidents").glob("*.json"))
    assert len(files) == 1
    loaded = evidence.load(files[0])
    assert loaded.winner.agent == "agent-2"
    assert loaded.timings == res.timings
    assert loaded.incident.id == res.incident.id
    assert loaded.deploy.mutant.operator == res.deploy.mutant.operator


def test_no_fix_rolls_back_and_marks_unhealed(tmp_path, monkeypatch):
    monkeypatch.delenv("BACKUP_API_KEY", raising=False)
    noop = json.dumps({"edits": [{
        "path": "shop/pricing.py", "old": "def line_cents", "new": "def line_cents"}]})
    llm = FakeLLM([noop, noop])
    ab = Antibody(ROOT, "fake-model", 2, llm=llm, incidents_dir=tmp_path / "incidents")

    async def go():
        await ab.up()
        try:
            prev = ab.proxy.upstream_port
            res = await ab.break_once(random.Random(2))
            return res, prev, ab.proxy.upstream_port
        finally:
            await ab.close()

    res, prev, after = asyncio.run(go())
    assert res.winner is None
    assert res.escalated is False
    assert after == prev


def test_backup_model_gets_one_try_when_the_swarm_fails(tmp_path, monkeypatch):
    from antibody import settings

    monkeypatch.setattr(settings, "MODELS", "groq:first,cerebras:last")
    monkeypatch.setenv("GROQ_API_KEY", "test")  # the fake model answers; nothing is sent
    monkeypatch.setenv("CEREBRAS_API_KEY", "test")
    rng = random.Random(1)
    preview = asyncio.run(build_deploy(ROOT, rng.choice(list_features(ROOT / "deploys")), rng))
    edit = preview.mutant.edit
    fix = json.dumps({"edits": [{"path": preview.mutant.path, "old": edit.new, "new": edit.old}]})
    llm = FakeLLM(["no idea", "no idea", fix])
    ab = Antibody(ROOT, "fake-model", 2, llm=llm, incidents_dir=tmp_path / "incidents")

    async def go():
        await ab.up()
        try:
            return await ab.break_once(random.Random(1))
        finally:
            await ab.close()

    res = asyncio.run(go())
    assert res.escalated and res.winner.agent == "escalation"
    assert res.winner.model == "cerebras:last"
    assert [c["backup"] for c in llm.calls] == [False, False, True]
    assert "backup model `cerebras:last`" in postmortem.render(res, "x")
