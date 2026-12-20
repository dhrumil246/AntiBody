from pathlib import Path

from antibody import evidence
from antibody.heal import recall
from antibody.swarm import build_prompt
from antibody.types import Candidate, Deploy, Edit, HealResult, Incident, Mutant, Sample


def _result(path: str, line: int, operator: str, old: str, new: str, invariant: str,
            healed: bool = True) -> HealResult:
    edit = Edit(path, old, new)
    sample = Sample(journey="cart_totals", method="GET", path="/cart/1", body=None, status=200,
                    response="{}", invariant=invariant, ok=False, detail="x", seed=1)
    incident = Incident(id=f"inc-{path.replace('/', '-')}-{line}-{operator}-{old}", deploy_id="d", detected_at=1.0,
                        samples=[sample], log_tail="")
    mutant = Mutant(path=path, line=line, operator=operator, before=old, after=new, edit=edit)
    deploy = Deploy(id="d", feature="reviews", feature_edits=[], mutant=mutant,
                    version_dir=Path("x"))
    cand = Candidate(agent="agent-1", model="m", edits=[edit], started=0.0, finished=1.0,
                     tokens=10, error=None) if healed else None
    return HealResult(incident=incident, deploy=deploy, winner=cand,
                      candidates=[cand] if cand else [], reports=[],
                      timings={"inject": 1, "detect": 2, "first_candidate": 3, "verified": 4,
                               "swapped": 5},
                      failed_requests=0, total_requests=1, escalated=False)


def _deploy(path: str, line: int, operator: str) -> Deploy:
    edit = Edit(path, "old", "new")
    mutant = Mutant(path=path, line=line, operator=operator, before="old", after="new", edit=edit)
    return Deploy(id="d", feature="reviews", feature_edits=[], mutant=mutant, version_dir=Path("x"))


def test_recall_prefers_exact_then_similar(tmp_path):
    evidence.save(_result("shop/app.py", 10, "delete_stmt", "a", "b", "tax"), tmp_path)
    evidence.save(_result("shop/app.py", 20, "delete_stmt", "c", "d", "tax"), tmp_path)
    evidence.save(_result("shop/pricing.py", 5, "swap_arith", "e", "f", "total"), tmp_path)
    evidence.save(_result("shop/app.py", 10, "delete_stmt", "g", "h", "tax", healed=False), tmp_path)

    out = recall(tmp_path, _deploy("shop/app.py", 10, "delete_stmt"))
    assert len(out) == 2
    assert out[0]["kind"] == "exact" and out[0]["line"] == "10"
    assert out[1]["kind"] == "similar" and out[1]["line"] == "20"
    assert all(m["old"] != "g" for m in out)  # unhealed incidents are never recalled


def test_recall_uses_overlapping_invariants(tmp_path):
    evidence.save(_result("shop/app.py", 30, "flip_compare", "a", "b", "line_total"), tmp_path)
    deploy = _deploy("shop/pricing.py", 1, "swap_arith")
    incident = Incident(id="i", deploy_id="d", detected_at=0.0,
                        samples=[Sample(journey="j", method="GET", path="/c/1", body=None,
                                        status=200, response="{}", invariant="line_total",
                                        ok=False, detail="x", seed=1)], log_tail="")
    out = recall(tmp_path, deploy, incident)
    assert len(out) == 1 and out[0]["kind"] == "similar"


def test_build_prompt_includes_immune_memory():
    incident = Incident(id="i", deploy_id="d", detected_at=0.0,
                        samples=[Sample(journey="j", method="GET", path="/c/1", body=None,
                                        status=200, response="{}", invariant="tax",
                                        ok=False, detail="x", seed=1)], log_tail="")
    source = {"shop/app.py": "def f():\n    pass\n"}
    mem = [{"incident": "inc-1", "feature": "reviews", "operator": "delete_stmt",
            "path": "shop/app.py", "line": "10", "agent": "agent-1", "kind": "exact",
            "old": "    pass", "new": "    return 1"}]
    _, user = build_prompt(incident, source, "trace-first", mem)
    assert "Immune memory" in user
    assert "shop/app.py:10" in user
    assert "    pass" in user and "    return 1" in user
    _, plain = build_prompt(incident, source, "trace-first")
    assert "Immune memory" not in plain
