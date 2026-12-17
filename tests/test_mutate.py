import random
from pathlib import Path

from antibody.mutate import OPERATORS, apply_site, find_sites, list_sites, make_mutant

ROOT = Path(__file__).resolve().parent.parent


def test_every_operator_produces_compiling_change():
    sources = {p.name: p.read_text() for p in (ROOT / "shop").glob("*.py")}
    for op in OPERATORS:
        checked = 0
        for name, src in sources.items():
            for site in find_sites(src, f"shop/{name}"):
                if site.op != op:
                    continue
                new_src = apply_site(src, site)
                assert new_src != src
                compile(new_src, name, "exec")
                checked += 1
        assert checked > 0, f"no sites for operator {op}"


def test_list_sites_returns_tuples():
    src = (ROOT / "shop/pricing.py").read_text()
    sites = list_sites(src, "shop/pricing.py")
    assert sites and all(len(s) == 3 and isinstance(s[1], int) for s in sites)


def test_mutant_edit_old_is_unique():
    rng = random.Random(7)
    for _ in range(30):
        m = make_mutant(ROOT, rng)
        src = (ROOT / m.path).read_text()
        assert src.count(m.edit.old) == 1
        new_src = src.replace(m.edit.old, m.edit.new, 1)
        compile(new_src, m.path, "exec")
        assert m.edit.old in m.before and m.before == m.edit.old


def test_seeded_rng_is_deterministic():
    a = make_mutant(ROOT, random.Random(42))
    b = make_mutant(ROOT, random.Random(42))
    assert a == b
