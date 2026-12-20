from antibody.heal import _edits_diff
from antibody.types import Edit


def test_edits_diff_marks_removed_and_added_lines():
    diff = _edits_diff([Edit("shop/app.py", "    pass\n", "    return 1\n")])
    assert "--- a/shop/app.py" in diff
    assert "+++ b/shop/app.py" in diff
    assert "-    pass" in diff
    assert "+    return 1" in diff


def test_edits_diff_empty_for_no_edits():
    assert _edits_diff([]) == ""
