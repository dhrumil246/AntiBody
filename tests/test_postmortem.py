from pathlib import Path

from antibody import evidence, postmortem

ROOT = Path(__file__).resolve().parent.parent


def _first(healed: bool):
    for p in sorted((ROOT / "runs/incidents").glob("*.json")):
        res = evidence.load(p)
        if (res.winner is not None) == healed:
            return res
    raise AssertionError("no saved incident of that kind")


def test_healed_postmortem_has_cause_fix_and_gates():
    res = _first(True)
    md = postmortem.render(res, "Wishlist")
    assert md.startswith("# Postmortem: Wishlist — healed")
    assert "## Root cause" in md and "## The fix" in md and "## Verification" in md
    assert res.winner.agent in md
    assert md.count("| pass |") == 5
    assert res.incident.id in md
    assert "healed in" in postmortem.title_line(res, "Wishlist")


def test_unhealed_postmortem_says_rolled_back():
    res = _first(False)
    md = postmortem.render(res, "Gift cards")
    assert "rolled back" in md
    assert "## The fix" not in md
    assert "could not heal" in postmortem.title_line(res, "Gift cards")


def test_every_saved_incident_renders():
    for p in (ROOT / "runs/incidents").glob("*.json"):
        assert "## Root cause" in postmortem.render(evidence.load(p), "X")
