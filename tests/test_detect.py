from antibody.detect import Detector
from antibody.types import Sample


def _sample(journey="cart_totals", invariant="tax", ok=False, status=200):
    return Sample(journey=journey, method="GET", path="/cart/1", body=None, status=status,
                  response="{}", invariant=invariant, ok=ok, detail="", seed=1)


def test_fires_after_three_failures_in_window():
    d = Detector(window_s=1.0, min_failures=3)
    assert d.feed([_sample(invariant="a")], 10.0) is None
    assert d.feed([_sample(invariant="b")], 10.2) is None
    inc = d.feed([_sample(invariant="c")], 10.4)
    assert inc is not None
    assert inc.detected_at == 10.4
    assert len(inc.samples) == 3


def test_does_not_fire_on_two():
    d = Detector(window_s=1.0, min_failures=3)
    assert d.feed([_sample(invariant="a"), _sample(invariant="b")], 5.0) is None
    # old failures fall out of the window
    assert d.feed([_sample(invariant="c")], 7.0) is None


def test_fires_once_until_reset():
    d = Detector(window_s=1.0, min_failures=3)
    assert d.feed([_sample(invariant=str(i)) for i in range(3)], 1.0) is not None
    assert d.feed([_sample(invariant=str(i)) for i in range(5)], 1.1) is None
    d.reset()
    assert d.feed([_sample(invariant=str(i)) for i in range(3)], 2.0) is not None


def test_connection_errors_count_and_log_tail_included():
    d = Detector(window_s=1.0, min_failures=3, log_tail=lambda: "Traceback: import boom")
    fails = [_sample(journey=f"j{i}", invariant="status", status=0) for i in range(3)]
    inc = d.feed(fails, 3.0)
    assert inc is not None
    assert "Traceback: import boom" in inc.log_tail
    assert all(s.status == 0 for s in inc.samples)
