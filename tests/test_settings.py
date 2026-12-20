import json
import re
from pathlib import Path

import pytest

from antibody import settings, stats
from antibody.workspaces import Workspaces

ROOT = Path(__file__).resolve().parent.parent


def test_every_setting_is_explained():
    code = (ROOT / "antibody" / "settings.py").read_text("utf-8")
    example = (ROOT / ".env.example").read_text("utf-8")
    names = set(re.findall(r'"(ANTIBODY_[A-Z_]+)"', code))
    assert len(names) > 25
    assert not [n for n in names if f"{n}=" not in example]


def test_numbers(monkeypatch):
    monkeypatch.setenv("ANTIBODY_X", "")
    assert settings.number("ANTIBODY_X", 5) == 5  # empty means the normal value
    monkeypatch.setenv("ANTIBODY_X", "12")
    assert settings.number("ANTIBODY_X", 5) == 12
    for bad in ("many", "0", "-3"):
        monkeypatch.setenv("ANTIBODY_X", bad)
        with pytest.raises(SystemExit, match="ANTIBODY_X"):
            settings.number("ANTIBODY_X", 5)


def test_source_link_never_shows_a_password(monkeypatch):
    monkeypatch.setenv("ANTIBODY_SOURCE_URL", "https://me:secret@github.com/me/fork.git")
    assert settings.source_url() == "https://github.com/me/fork"


def test_benchmarks_come_from_the_saved_runs(tmp_path):
    def row(healed, ms):
        return {"model": "m", "healed": healed, "first_candidate_ms": ms, "verified_swap_ms": ms,
                "detect_to_swap_ms": ms, "failed_requests": 1, "total_requests": 10}
    (tmp_path / "bench.json").write_text(json.dumps({"rows": [row(True, 2), row(True, 4), row(False, 99)]}))
    (tmp_path / "bench-old.json").write_text("not json")
    (run,) = stats.benchmarks(tmp_path)
    assert (run["healed"], run["total"], run["models"][0]["detect_to_swap_ms"]) == (2, 3, 3)
    assert (run["models"][0]["failed"], run["models"][0]["requests"]) == (3, 30)


def test_the_example_is_open_but_private_projects_never_are(tmp_path):
    spaces = Workspaces("m", 1, root=tmp_path, example="Me/Shop")

    def save(account, name, **extra):
        d = tmp_path / account / name
        d.mkdir(parents=True)
        ws = {"id": name, "repo": "me/shop", "branch": "main", "private": False, "can_push": True,
              "error": "x", "result": {"complete": True, "checked_at": 1, "agents": {"asked": 1}}, **extra}
        (d / "workspace.json").write_text(json.dumps(ws))

    assert spaces.public_example() is None
    save("a", "me__secret", repo="me/secret")
    save("b", "me__shop", private=True)
    assert spaces.public_example() is None
    save("c", "me__shop")
    save("d", "me__shop", result={"complete": True, "checked_at": 5, "agents": {"asked": 1}})
    got = spaces.public_example()
    assert got["result"]["checked_at"] == 5
    assert set(got) == {"id", "repo", "branch", "result", "example"}
