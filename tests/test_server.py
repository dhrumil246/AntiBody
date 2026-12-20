from pathlib import Path

from fastapi.testclient import TestClient

from antibody import evidence
from antibody.heal import Antibody
from antibody.llm import FakeLLM
from antibody.server import create_app
from antibody.types import (Candidate, Deploy, Edit, GateReport, HealResult, Incident, Mutant,
                            Sample)

ROOT = Path(__file__).resolve().parent.parent


def _fake_result() -> HealResult:
    edit = Edit("shop/pricing.py", "a", "b")
    sample = Sample(journey="cart_totals", method="GET", path="/cart/1", body=None, status=200,
                    response="{}", invariant="tax", ok=False, detail="expected 2088", seed=1)
    incident = Incident(id="inc-1", deploy_id="d", detected_at=1.0, samples=[sample], log_tail="")
    mutant = Mutant(path="shop/pricing.py", line=1, operator="flip_compare",
                    before="a", after="b", edit=edit)
    deploy = Deploy(id="d", feature="wishlist", feature_edits=[], mutant=mutant,
                    version_dir=Path("x"))
    cand = Candidate(agent="agent-2", model="fake", edits=[edit], started=0.0, finished=0.5,
                     tokens=50, error=None)
    report = GateReport(agent="agent-2", gates={"V1": True, "V2": True, "V3": True,
                                                "V4": True, "V5": True},
                        reasons={}, passed=True, ms=900)
    return HealResult(incident=incident, deploy=deploy, winner=cand, candidates=[cand],
                      reports=[report],
                      timings={"inject": 1, "detect": 2, "first_candidate": 3,
                               "verified": 4, "swapped": 5},
                      failed_requests=1, total_requests=10, escalated=False)


def test_break_returns_409_when_busy(tmp_path):
    ab = Antibody(ROOT, "fake", 1, llm=FakeLLM([]), incidents_dir=tmp_path)
    client = TestClient(create_app(ab))
    ab.busy = True
    r = client.post("/break")
    assert r.status_code == 409
    assert r.json() == {"busy": True}


def test_incidents_lists_saved_evidence(tmp_path):
    evidence.save(_fake_result(), tmp_path)
    ab = Antibody(ROOT, "fake", 1, llm=FakeLLM([]), incidents_dir=tmp_path)
    client = TestClient(create_app(ab))
    r = client.get("/incidents")
    assert r.status_code == 200
    items = r.json()
    assert len(items) == 1
    assert items[0]["id"] == "inc-1"
    assert items[0]["healed"] is True
    assert items[0]["feature_title"] == "Wishlist"
    detail = client.get("/incidents/inc-1").json()
    assert detail["winner"]["agent"] == "agent-2"
    assert "-a" in detail["winner_diff"] and "+b" in detail["winner_diff"]
    assert client.get("/incidents/nope").status_code == 404
    assert "<title>Antibody" in client.get("/").text


def test_plant_menu_config_postmortem_and_sources(tmp_path):
    ab = Antibody(ROOT, "fake", 1, llm=FakeLLM([]), incidents_dir=ROOT / "runs/incidents")
    client = TestClient(create_app(ab))
    cfg = client.get("/config").json()
    assert cfg["pr_repo"] is None and len(cfg["features"]) == 3
    menu = client.get("/plant/wishlist").json()
    assert menu["title"] == "Wishlist" and menu["sites"]
    assert client.get("/plant/nope").status_code == 404
    first = client.get("/incidents").json()[0]["id"]
    detail = client.get(f"/incidents/{first}").json()
    m = detail["deploy"]["mutant"]["edit"]
    assert m["new"] in detail["sources"][m["path"]].replace("\r\n", "\n")
    pm = client.get(f"/incidents/{first}/postmortem")
    assert pm.status_code == 200 and "# Postmortem" in pm.text
    assert client.get("/incidents/nope/postmortem").status_code == 404


def test_plant_rejects_bad_input_and_cross_origin(tmp_path):
    ab = Antibody(ROOT, "fake", 1, llm=FakeLLM([]), incidents_dir=tmp_path)
    client = TestClient(create_app(ab))
    assert client.post("/plant", json={"feature": "nope"}).status_code == 400
    r = client.post("/plant", json={"feature": "wishlist",
                                    "custom": {"path": "shop/pricing.py", "line": 1,
                                               "text": "def broken("}})
    assert r.status_code == 422 and "compile" in r.json()["error"]
    assert ab.busy is False
    r = client.post("/plant", json={"feature": "wishlist", "site_id": "x"},
                    headers={"origin": "https://evil.example"})
    assert r.status_code == 403
