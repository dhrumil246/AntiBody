"""The benchmark numbers the pages show, worked out from the saved runs in runs/report."""
import json
import statistics
from pathlib import Path


def benchmarks(folder: Path) -> list[dict]:
    """One entry per saved run, the latest (bench.json) first."""
    out = []
    for p in sorted(folder.glob("bench*.json"), key=lambda p: (p.name != "bench.json", p.name)):
        try:
            data = json.loads(p.read_text("utf-8"))
            rows = data["rows"]
            models = []
            for model in dict.fromkeys(r["model"] for r in rows):
                mine = [r for r in rows if r["model"] == model]
                healed = [r for r in mine if r["healed"]]

                def middle(key: str) -> float | None:
                    return statistics.median(r[key] for r in healed) if healed else None

                models.append({
                    "model": model, "healed": len(healed), "total": len(mine),
                    "first_ms": middle("first_candidate_ms"), "swap_ms": middle("verified_swap_ms"),
                    "detect_to_swap_ms": middle("detect_to_swap_ms"),
                    "failed": sum(r.get("failed_requests", 0) for r in mine),
                    "requests": sum(r.get("total_requests", 0) for r in mine)})
        except (OSError, ValueError, KeyError, TypeError):
            continue
        out.append({"file": p.with_suffix(".md").name, "platform": data.get("platform", ""),
                    "note": data.get("note", ""), "models": models,
                    "healed": sum(m["healed"] for m in models),
                    "total": sum(m["total"] for m in models)})
    return out
