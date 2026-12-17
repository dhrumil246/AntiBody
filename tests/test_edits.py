import pytest

from antibody.edits import EditError, apply_edits, parse_edits
from antibody.types import Edit


def _shop(tmp_path, text="def f():\n    return 1\n"):
    root = tmp_path / "v"
    (root / "shop").mkdir(parents=True)
    (root / "shop" / "app.py").write_text(text)
    return root


def test_apply_single_edit_returns_diff(tmp_path):
    root = _shop(tmp_path)
    diff = apply_edits(root, [Edit("shop/app.py", "return 1", "return 2")])
    assert "-    return 1" in diff and "+    return 2" in diff
    assert "return 2" in (root / "shop" / "app.py").read_text()


def test_old_not_found_raises_and_writes_nothing(tmp_path):
    root = _shop(tmp_path)
    edits = [Edit("shop/app.py", "return 1", "return 2"), Edit("shop/app.py", "nope", "x")]
    with pytest.raises(EditError) as ei:
        apply_edits(root, edits)
    assert ei.value.reason == "old_not_found"
    assert "return 1" in (root / "shop" / "app.py").read_text()


def test_old_not_unique_raises(tmp_path):
    root = _shop(tmp_path, "x = 1\nx = 1\n")
    with pytest.raises(EditError) as ei:
        apply_edits(root, [Edit("shop/app.py", "x = 1", "x = 2")])
    assert ei.value.reason == "old_not_unique"


def test_path_outside_shop_forbidden(tmp_path):
    root = _shop(tmp_path)
    for path in ["shop_tests/public/test_shop.py", "../evil.py", "/etc/passwd", "shop/../x.py"]:
        with pytest.raises(EditError) as ei:
            apply_edits(root, [Edit(path, "a", "b")])
        assert ei.value.reason == "forbidden_path"


def test_parse_edits_from_fenced_reply():
    reply = 'Here is my fix:\n```json\n{"edits": [{"path": "shop/pricing.py", "old": "a", "new": "b"}]}\n```\nDone.'
    edits = parse_edits(reply)
    assert edits == [Edit("shop/pricing.py", "a", "b")]


def test_parse_edits_garbage_bad_format():
    for junk in ["no json here", '{"foo": 1}', '{"edits": [{"path": 1}]}', '{"edits": "x"}']:
        with pytest.raises(EditError) as ei:
            parse_edits(junk)
        assert ei.value.reason == "bad_format"
