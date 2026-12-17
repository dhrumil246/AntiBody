import json
from pathlib import Path

from antibody.types import HealResult

INCIDENTS_DIR = Path("runs/incidents")


def save(result: HealResult, out_dir: Path = INCIDENTS_DIR) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{result.incident.id}.json"
    data = result.to_dict()
    data["models"] = sorted({c.model for c in result.candidates} | (
        {result.winner.model} if result.winner else set()))
    path.write_text(json.dumps(data, indent=2, default=str))
    return path


def load(path: Path) -> HealResult:
    return HealResult.from_dict(json.loads(Path(path).read_text()))
