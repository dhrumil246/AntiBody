import json
from pathlib import Path

from antibody import settings
from antibody.types import HealResult

INCIDENTS_DIR = Path("runs/incidents")


def save(result: HealResult, out_dir: Path = INCIDENTS_DIR) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{result.incident.id}.json"
    data = result.to_dict()
    data["models"] = sorted({c.model for c in result.candidates} | (
        {result.winner.model} if result.winner else set()))
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    return path


def load(path: Path) -> HealResult:
    return HealResult.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def replay(path: Path, base: Path | None = None, port: int = settings.SHOP_PORT + 16) -> dict:
    """Re-run V1-V5 from saved evidence with zero model calls."""
    import asyncio

    from antibody.inject import load_feature
    from antibody.verify import gauntlet
    from antibody.versions import make_version

    import uuid

    result = load(path)
    if result.winner is None:
        return {"matches": True, "gates": {}, "saved_gates": {}, "note": "unhealed incident"}
    base = Path(base) if base else Path(".")
    _, feature_edits = load_feature(result.deploy.feature, base / "deploys")
    broken = make_version(base, feature_edits + [result.deploy.mutant.edit],
                          f"replay-{uuid.uuid4().hex[:12]}")
    rep = asyncio.run(gauntlet(broken, result.deploy, result.incident, result.winner,
                               port, keep_on_pass=False))
    saved = next((r for r in result.reports
                  if r.agent == result.winner.agent and r.passed), None)
    saved_gates = saved.gates if saved else {}
    matches = rep.passed and rep.gates == saved_gates
    return {"matches": matches, "gates": rep.gates, "saved_gates": saved_gates,
            "reasons": rep.reasons}
