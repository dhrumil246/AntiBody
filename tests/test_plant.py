import asyncio
import random
from pathlib import Path

import pytest

from antibody import plant
from antibody.inject import NoVisibleMutant, build_planted_deploy

ROOT = Path(__file__).resolve().parent.parent


def test_menu_lists_compiling_sites_with_previews():
    m = plant.menu(ROOT, "gift_cards")
    assert m["title"] == "Gift cards"
    assert set(m["files"]) >= {"shop/app.py", "shop/pricing.py"}
    assert "gift" in m["files"]["shop/app.py"].lower()  # feature is applied
    sites = m["sites"]
    assert len(sites) > 20
    assert len({s["id"] for s in sites}) == len(sites)
    for s in sites:
        assert s["path"] in plant.PLANTABLE
        assert s["before"] != s["after"]
        assert s["label"] == plant.OP_LABELS[s["op"]]
        # the preview's first line is the line the UI anchors the bug to
        first = s["before"].splitlines()[0] if s["before"] else ""
        if first:
            assert m["files"][s["path"]].splitlines()[s["line"] - 1] == first


def test_site_edit_round_trips_and_rejects_unknown():
    m = plant.menu(ROOT, "wishlist")
    s = next(x for x in m["sites"] if x["op"] == "flip_compare")
    edit, op = plant.site_edit(ROOT, "wishlist", s["id"])
    assert op == "flip_compare" and edit.path == s["path"]
    with pytest.raises(plant.PlantError):
        plant.site_edit(ROOT, "wishlist", "shop/app.py:0:nope")


def test_custom_edit_validates():
    files = plant.feature_sources(ROOT, "reviews")[1]
    lines = files["shop/pricing.py"].splitlines()
    n = next(i for i, ln in enumerate(lines, 1) if "* 8 + 50" in ln)
    edit = plant.custom_edit(ROOT, "reviews", "shop/pricing.py", n,
                             lines[n - 1].replace("* 8 + 50", "* 9 + 50"))
    assert "* 9 + 50" in edit.new and "* 8 + 50" in edit.old
    with pytest.raises(plant.PlantError, match="compile"):
        plant.custom_edit(ROOT, "reviews", "shop/pricing.py", n, "    return (")
    with pytest.raises(plant.PlantError, match="unchanged"):
        plant.custom_edit(ROOT, "reviews", "shop/pricing.py", n, lines[n - 1])
    with pytest.raises(plant.PlantError):
        plant.custom_edit(ROOT, "reviews", "shop/db.py", 1, "x = 1")
    with pytest.raises(plant.PlantError):
        plant.custom_edit(ROOT, "reviews", "../antibody/heal.py", 1, "x = 1")


def test_planted_tax_bug_is_traffic_visible():
    files = plant.feature_sources(ROOT, "wishlist")[1]
    lines = files["shop/pricing.py"].splitlines()
    n = next(i for i, ln in enumerate(lines, 1) if "* 8 + 50" in ln)
    edit = plant.custom_edit(ROOT, "wishlist", "shop/pricing.py", n,
                             lines[n - 1].replace("* 8", "* 9"))
    deploy = asyncio.run(build_planted_deploy(ROOT, "wishlist", edit, "custom", random.Random(3)))
    assert deploy.mutant.planted and deploy.mutant.operator == "custom"
    assert deploy.mutant.path == "shop/pricing.py" and deploy.mutant.line == n
    assert "* 9" in (deploy.version_dir / "shop/pricing.py").read_text(encoding="utf-8")


def test_invisible_planted_bug_is_rejected():
    files = plant.feature_sources(ROOT, "wishlist")[1]
    lines = files["shop/app.py"].splitlines()
    n = next(i for i, ln in enumerate(lines, 1) if 'return {"ok": True}' in ln)
    # health is not on any customer journey
    edit = plant.custom_edit(ROOT, "wishlist", "shop/app.py", n,
                             lines[n - 1].replace("True", '"yes"'))
    with pytest.raises(NoVisibleMutant, match="didn't notice"):
        asyncio.run(build_planted_deploy(ROOT, "wishlist", edit, "custom", random.Random(3)))


def test_rarely_visible_planted_bug_is_rejected():
    # rating <= 1 only breaks one-star reviews: about 3 traffic passes in 10 see it, far too few
    # for the detector's three failures a second, so the heal would time out with the bug live
    edit, _ = plant.site_edit(ROOT, "reviews", next(
        s["id"] for s in plant.menu(ROOT, "reviews")["sites"]
        if s["op"] == "flip_compare" and "rating <= 1" in s["after"]))
    with pytest.raises(NoVisibleMutant, match="only sometimes"):
        asyncio.run(build_planted_deploy(ROOT, "reviews", edit, "flip_compare", random.Random(3)))
