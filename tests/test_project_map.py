from pathlib import Path

from antibody.project_map import build_map

ROOT = Path(__file__).resolve().parent.parent


def _fn(m, path, name):
    (f,) = [f for f in m["files"] if f["path"] == path]
    (fn,) = [x for x in f["functions"] if x["name"] == name]
    return fn


def test_maps_the_demo_shop():
    sources = {f"shop/{p.name}": p.read_text(encoding="utf-8") for p in (ROOT / "shop").glob("*.py")}
    m = build_map(sources)
    assert ["shop/app.py", "shop/db.py"] in m["edges"]
    assert ["shop/app.py", "shop/pricing.py"] in m["edges"]
    assert {e["name"] for e in m["external"]} >= {"fastapi", "SQLite"}
    checkout = _fn(m, "shop/app.py", "checkout")
    assert checkout["route"].startswith("POST /cart/")
    assert ["shop/app.py", "cart_view"] in checkout["calls"]
    assert ["shop/db.py", "connect"] in checkout["calls"]


def test_import_styles_and_methods():
    m = build_map({
        "pkg/__init__.py": "",
        "pkg/a.py": "from . import b\nfrom .b import helper as h\nimport pkg.c\nimport os\n\n"
                    "class A:\n    def run(self):\n        self.step()\n        h()\n"
                    "        b.helper()\n        pkg.c.go()\n        unknown.go()\n\n"
                    "    def step(self):\n        return os.getcwd()\n",
        "pkg/b.py": "def helper():\n    return 1\n",
        "pkg/c.py": "from pkg.b import helper\n\ndef go():\n    return helper()\n",
        "src/lib/x.py": "import lib.y\nimport requests\n",
        "src/lib/y.py": "Y = 1\n",
    })
    assert m["edges"] == [["pkg/a.py", "pkg/b.py"], ["pkg/a.py", "pkg/c.py"],
                          ["pkg/c.py", "pkg/b.py"], ["src/lib/x.py", "src/lib/y.py"]]
    assert _fn(m, "pkg/a.py", "A.run")["calls"] == [
        ["pkg/a.py", "A.step"], ["pkg/b.py", "helper"], ["pkg/c.py", "go"]]
    assert m["external"] == [{"name": "requests", "used_by": ["src/lib/x.py"]}]
    assert "pkg/__init__.py" not in [f["path"] for f in m["files"]]


def test_a_file_that_does_not_parse_is_still_shown():
    m = build_map({"a.py": "import b\n", "b.py": "def broken(:\n"})
    assert m["edges"] == [["a.py", "b.py"]]
    assert [f["path"] for f in m["files"] if f.get("unreadable")] == ["b.py"]
