import uuid
from typing import Callable

from antibody.types import Incident, Sample


class Detector:
    """Fires one Incident when enough failed samples arrive inside a time window."""

    def __init__(self, window_s: float = 1.0, min_failures: int = 3,
                 log_tail: Callable[[], str] = lambda: "", deploy_id: str = ""):
        self.window_s = window_s
        self.min_failures = min_failures
        self.log_tail = log_tail
        self.deploy_id = deploy_id
        self._recent: list[tuple[float, Sample]] = []
        self._fired = False

    def feed(self, samples: list[Sample], now: float) -> Incident | None:
        for s in samples:
            if not s.ok:
                self._recent.append((now, s))
        cutoff = now - self.window_s
        self._recent = [(t, s) for t, s in self._recent if t >= cutoff]
        if self._fired or len(self._recent) < self.min_failures:
            return None
        self._fired = True
        distinct: list[Sample] = []
        seen: set[tuple[str, str]] = set()
        for _, s in self._recent:
            key = (s.journey, s.invariant)
            if key in seen:
                continue
            seen.add(key)
            distinct.append(s)
            if len(distinct) == 8:
                break
        return Incident(
            id=f"inc-{int(now * 1000)}-{uuid.uuid4().hex[:6]}",
            deploy_id=self.deploy_id,
            detected_at=now,
            samples=distinct,
            log_tail=self.log_tail(),
        )

    def reset(self) -> None:
        self._recent.clear()
        self._fired = False
