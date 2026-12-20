from __future__ import annotations

import types
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any, Union, get_args, get_origin, get_type_hints


def _coerce(t, v):
    if v is None:
        return None
    origin = get_origin(t)
    if origin in (Union, types.UnionType):
        args = [a for a in get_args(t) if a is not type(None)]
        return _coerce(args[0], v)
    if origin in (list, tuple):
        return [_coerce(get_args(t)[0], x) for x in v]
    if origin is dict:
        return {k: _coerce(get_args(t)[1], x) for k, x in v.items()}
    if t is Path:
        return Path(v)
    if is_dataclass(t):
        return _load(t, v)
    return v


def _load(cls, d: dict[str, Any]):
    hints = get_type_hints(cls)
    return cls(**{f.name: _coerce(hints[f.name], d[f.name]) for f in fields(cls) if f.name in d})


class _Ser:
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]):
        return _load(cls, d)


@dataclass(frozen=True)
class Edit(_Ser):
    path: str
    old: str
    new: str


@dataclass
class Mutant(_Ser):
    path: str
    line: int
    operator: str
    before: str
    after: str
    edit: Edit
    planted: bool = False  # chosen by a viewer in the UI instead of sampled at random


@dataclass
class Deploy(_Ser):
    id: str
    feature: str
    feature_edits: list[Edit]
    mutant: Mutant
    version_dir: Path


@dataclass
class Sample(_Ser):
    journey: str
    method: str
    path: str
    body: dict | None
    status: int
    response: str
    invariant: str
    ok: bool
    detail: str
    seed: int = 0


@dataclass
class Incident(_Ser):
    id: str
    deploy_id: str
    detected_at: float
    samples: list[Sample]
    log_tail: str


@dataclass
class Candidate(_Ser):
    agent: str
    model: str
    edits: list[Edit]
    started: float
    finished: float
    tokens: int
    error: str | None


@dataclass
class GateReport(_Ser):
    agent: str
    gates: dict[str, bool]
    reasons: dict[str, str]
    passed: bool
    ms: int
    details: dict[str, str] = field(default_factory=dict)


@dataclass
class HealResult(_Ser):
    incident: Incident
    deploy: Deploy
    winner: Candidate | None
    candidates: list[Candidate]
    reports: list[GateReport]
    timings: dict[str, int]
    failed_requests: int
    total_requests: int
    escalated: bool
    memory: list[dict[str, str]] = field(default_factory=list)
