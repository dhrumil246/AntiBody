"""Fast-vs-slow benchmark: same seed-derived deploys healed with each model."""
import json
import platform
import random
import statistics
from pathlib import Path

from antibody import settings
from antibody.heal import Antibody

BASE = Path(".")
REPORT_DIR = Path("runs/report")


def _render(rows: list[dict], n: int, seed: int, models: list[str]) -> str:
    lines = [f"# Benchmark — n={n} per model, seed={seed}", "",
             "Time to verified swap is measured from the start of the break (inject); "
             "detect→swap subtracts detection time.", ""]
    for model in models:
        mrows = [r for r in rows if r["model"] == model]
        healed = [r for r in mrows if r.get("healed")]
        lines += [f"## Model `{model}`", "",
                  "| incident | bug | healed | ms to first candidate | ms to verified swap | "
                  "detect→swap ms | failed / total |",
                  "|---|---|---|---|---|---|---|"]
        for r in mrows:
            if "error" in r:
                lines.append(f"| {r['seed']} | – | error: {r['error'][:40]} | – | – | – | – |")
                continue
            lines.append(
                f"| {r['seed']} | {r['operator']} ({r['file']}) | "
                f"{'yes (' + str(r['winner']) + ')' if r['healed'] else 'no'} | "
                f"{r['first_candidate_ms']} | {r['verified_swap_ms']} | "
                f"{r['detect_to_swap_ms']} | {r['failed_requests']} / {r['total_requests']} |")
        if healed:
            med_swap = statistics.median(r["verified_swap_ms"] for r in healed)
            med_d2s = statistics.median(r["detect_to_swap_ms"] for r in healed)
            med_first = statistics.median(r["first_candidate_ms"] for r in healed)
            lines += ["",
                      f"- Heal rate: {len(healed)}/{len(mrows)} "
                      f"({100 * len(healed) / max(len(mrows), 1):.0f}%)",
                      f"- Median ms to first candidate: {med_first:.0f}",
                      f"- Median ms to verified swap: {med_swap:.0f}",
                      f"- Median detect→swap ms: {med_d2s:.0f}",
                      f"- Failed requests: {sum(r.get('failed_requests', 0) for r in mrows)} of "
                      f"{sum(r.get('total_requests', 0) for r in mrows)}"]
        else:
            lines += ["", f"- Heal rate: 0/{len(mrows)}"]
        lines.append("")
    return "\n".join(lines)


async def run(n: int, seed: int, models: list[str], base: Path = BASE,
              report_dir: Path = REPORT_DIR) -> Path:
    swarm_n = settings.AGENTS
    rows: list[dict] = []
    for model in models:
        ab = Antibody(base, model, swarm_n)
        await ab.up()
        try:
            for i in range(n):
                key = f"{seed}:{i}"
                try:
                    res = await ab.break_once(random.Random(key))
                except Exception as e:  # noqa: BLE001
                    rows.append({"model": model, "seed": key, "error": f"{type(e).__name__}: {e}",
                                 "healed": False})
                    continue
                rows.append({
                    "model": model, "seed": key, "incident": res.incident.id,
                    "feature": res.deploy.feature, "operator": res.deploy.mutant.operator,
                    "file": f"{res.deploy.mutant.path}:{res.deploy.mutant.line}",
                    "healed": res.winner is not None,
                    "winner": res.winner.agent if res.winner else None,
                    "first_candidate_ms": res.timings["first_candidate"],
                    "verified_swap_ms": res.timings["swapped"],
                    "detect_to_swap_ms": res.timings["swapped"] - res.timings["detect"],
                    "failed_requests": res.failed_requests,
                    "total_requests": res.total_requests,
                    "escalated": res.escalated,
                })
        finally:
            await ab.close()

    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "bench.json").write_text(json.dumps({"platform": {"Darwin": "macOS"}.get(
        platform.system(), platform.system()), "n": n, "seed": seed, "rows": rows},
                                                      indent=2))
    md = report_dir / "bench.md"
    md.write_text(_render(rows, n, seed, models), encoding="utf-8")
    return md
