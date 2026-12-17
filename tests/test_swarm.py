import asyncio
import json
from pathlib import Path

from antibody.llm import FakeLLM
from antibody.swarm import STRATEGIES, build_prompt, run_swarm
from antibody.types import Incident, Sample

ROOT = Path(__file__).resolve().parent.parent

GOOD = json.dumps({"edits": [{"path": "shop/pricing.py",
                              "old": "(amount * 8 + 50) // 100",
                              "new": "(amount * 8 + 50) // 100"}]})


def _incident():
    s = Sample(journey="cart_totals", method="GET", path="/cart/1", body=None, status=200,
               response='{"tax_cents": 2087}', invariant="tax", ok=False,
               detail="expected 2088", seed=1)
    return Incident(id="inc-1", deploy_id="d1", detected_at=1.0, samples=[s],
                    log_tail="line one\nline two")


def _source():
    return {f"shop/{p.name}": p.read_text() for p in sorted((ROOT / "shop").glob("*.py"))}


def test_yields_in_completion_order():
    llm = FakeLLM([(GOOD, 0.15), (GOOD, 0.01)])
    inc = _incident()

    async def go():
        return [c async for c in run_swarm(inc, _source(), "m", 2, llm=llm)]

    cands = asyncio.run(go())
    assert [c.agent for c in cands] == ["agent-2", "agent-1"]
    assert all(c.error is None and c.edits for c in cands)


def test_agent_error_becomes_candidate_with_error():
    llm = FakeLLM([RuntimeError("429 rate limited"), "not json at all"])
    inc = _incident()

    async def go():
        return [c async for c in run_swarm(inc, _source(), "m", 2, llm=llm)]

    cands = asyncio.run(go())
    by_agent = {c.agent: c for c in cands}
    assert by_agent["agent-1"].error and "429" in by_agent["agent-1"].error
    assert by_agent["agent-1"].edits == []
    assert by_agent["agent-2"].error == "bad_format"
    assert by_agent["agent-2"].edits == []


def test_prompt_excludes_tests_and_deploy_info():
    inc = _incident()
    system, user = build_prompt(inc, _source(), STRATEGIES[0])
    text = (system + user).lower()
    for banned in ["shop_tests", "deploy", "mutant", "gift cards", "wishlist", "reviews",
                   "@@", "--- ", "+++ "]:
        assert banned not in text, banned
    assert "shop/app.py" in user and "shop/pricing.py" in user


def test_strategies_distinct_per_agent():
    llm = FakeLLM([GOOD] * 8)
    inc = _incident()

    async def go():
        return [c async for c in run_swarm(inc, _source(), "m", 8, llm=llm)]

    cands = asyncio.run(go())
    assert len(cands) == 8
    users = [c["user"] for c in llm.calls]
    hints = [next((s for s in STRATEGIES if f"Strategy hint: {s}" in u), None) for u in users]
    assert None not in hints
    assert len(set(hints)) == 8
