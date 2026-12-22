import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

from antibody import settings

# The label the agents carry. Every call goes through the chain in ANTIBODY_MODELS.
CHAIN = "chain"
PROMPT = (
    "Write a concise Python function that validates a shopping cart, explaining each "
    "business rule it enforces. Keep going until you have written about 400 tokens."
)


async def _one(model: str, idx: int) -> dict:
    from antibody import llm

    t0 = time.perf_counter()
    try:
        _, toks, secs = await llm.complete(model, "", PROMPT, timeout=60)
        return {"i": idx, "ok": True, "tokens": toks, "secs": secs,
                "tok_s": toks / secs if secs else 0.0}
    except Exception as e:  # noqa: BLE001
        status = getattr(e, "status_code", None)
        return {"i": idx, "ok": False, "status": status, "secs": time.perf_counter() - t0,
                "err": f"{type(e).__name__}: {str(e)[:200]}"}


async def spike(model: str, n: int) -> dict:
    single = await _one(model, 0)
    t0 = time.perf_counter()
    conc = await asyncio.gather(*(_one(model, i) for i in range(1, n + 1)))
    wall = time.perf_counter() - t0
    ok = [r for r in conc if r["ok"]]
    rate_limited = sum(1 for r in conc if not r["ok"] and r.get("status") == 429)
    print(f"\nmodel: {model}")
    for r in [single] + conc:
        if r["ok"]:
            print(f"  call {r['i']:>2}: {r['tokens']:>4} tok  {r['secs']:.2f}s  {r['tok_s']:.0f} tok/s")
        else:
            print(f"  call {r['i']:>2}: FAIL status={r.get('status')} {r['err']}")
    print(f"  single: {single.get('tok_s', 0):.0f} tok/s | {n} concurrent: "
          f"{len(ok)}/{n} ok, {rate_limited} 429s, wall {wall:.2f}s, "
          f"aggregate {sum(r['tokens'] for r in ok) / wall:.0f} tok/s")
    return {"model": model, "single": single, "concurrent": conc,
            "wall_s": wall, "ok": len(ok), "rate_limited": rate_limited}


def _swarm_spike(n: int) -> None:
    from antibody.swarm import run_swarm
    from antibody.types import Incident, Sample

    sample = Sample(
        journey="cart_totals", method="GET", path="/cart/1", body=None, status=200,
        response='{"items": [{"product_id": 1, "qty": 2, "unit_cents": 1999, "line_cents": 3998}, '
                 '{"product_id": 11, "qty": 1, "unit_cents": 24999, "line_cents": 24999}], '
                 '"subtotal_cents": 28997, "discount_cents": 2899, "tax_cents": 2087, '
                 '"total_cents": 28185}',
        invariant="tax", ok=False, detail="expected 2088", seed=1,
    )
    incident = Incident(id="spike", deploy_id="", detected_at=0.0, samples=[sample], log_tail="")
    source = {f"shop/{p.name}": p.read_text(encoding="utf-8") for p in sorted(Path("shop").glob("*.py"))}
    model = CHAIN

    async def go():
        async for c in run_swarm(incident, source, model, n):
            print(f"{c.agent}: error={c.error} tokens={c.tokens} "
                  f"secs={c.finished - c.started:.2f} edits={len(c.edits)}")
            for e in c.edits:
                print(f"   {e.path}: {e.old[:60]!r} -> {e.new[:60]!r}")

    asyncio.run(go())


def _up() -> None:
    import uvicorn

    from antibody.heal import Antibody
    from antibody.server import create_app

    model = CHAIN
    n = settings.AGENTS
    ab = Antibody(Path("."), model, n, pr_repo=os.environ.get("ANTIBODY_PR_REPO") or None)

    async def serve():
        await ab.up()
        server = uvicorn.Server(uvicorn.Config(create_app(ab), host="127.0.0.1", port=settings.PORT,
                                               log_level="warning"))
        try:
            await server.serve()
        finally:
            await ab.close()

    asyncio.run(serve())


def _replay(target: str) -> None:
    from antibody import evidence

    p = Path(target)
    files = sorted(p.glob("*.json")) if p.is_dir() else [p]
    all_match = True
    for f in files:
        res = evidence.replay(f)
        all_match = all_match and res["matches"]
        gates = "".join(g[-1] if res["gates"].get(g) else "x" for g in ("V1", "V2", "V3", "V4", "V5"))
        line = f"{f.stem}: gates={gates or '-'} matches: {str(res['matches']).lower()}"
        if not res["matches"]:
            line += f" reasons={res.get('reasons')}"
        print(line)
    if not files:
        raise SystemExit(f"no evidence files in {target}")
    raise SystemExit(0 if all_match else 1)


def _models() -> None:
    from antibody import llm

    used = {m.name for m in llm.chain()}
    for entry in settings.MODELS.split(","):
        service, _, model = (p.strip() for p in entry.strip().partition(":"))
        if not service:
            continue
        name = f"{service}:{model}"
        if name in used:
            print(f"  ready    {name}")
        else:
            _, key_name = llm.SERVICES.get(service, ("", f"{service.upper()}_API_KEY"))
            print(f"  no key   {name}   (set {key_name or service.upper() + '_BASE_URL'} in .env)")
    print(f"\n{len(used)} model(s) ready. Calls start at a different one each time and move on "
          "when one is busy or out of free quota.")


def _bench(n: int, seed: int, models: str | None) -> None:
    from antibody import bench

    if not models:
        models = CHAIN
    md = asyncio.run(bench.run(n, seed, [m for m in models.split(",") if m]))
    print(md.read_text(encoding="utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser(prog="antibody")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("up", help="run the live shop, heal loop and dashboard")
    rp = sub.add_parser("replay", help="re-verify saved incidents offline with no model calls")
    rp.add_argument("target", help="evidence file or directory")
    bp = sub.add_parser("bench", help="run n seeded incidents per model and write the report")
    bp.add_argument("--n", type=int, default=30)
    bp.add_argument("--seed", type=int, default=1)
    bp.add_argument("--models", default=None,
                    help="comma-separated service:model names from the chain; default: the whole chain")
    pp = sub.add_parser("pr-setup", help="create the GitHub demo repo that receives fix PRs")
    pp.add_argument("repo", help="owner/name, e.g. you/antibody-demo-shop")
    sub.add_parser("models", help="list the models in the chain and which keys are missing (no AI calls)")
    sp = sub.add_parser("spike", help="measure latency and tokens/s of each model in the chain")
    sp.add_argument("--models", default=None, help="comma-separated service:model; default: every one")
    sp.add_argument("--n", type=int, default=settings.AGENTS)
    sp.add_argument("--swarm", action="store_true", help="run one live swarm on a hand-made incident")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        # Windows consoles default to cp1252, which cannot print the reports' arrows
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.cmd == "up":
        _up()
    elif args.cmd == "replay":
        _replay(args.target)
    elif args.cmd == "pr-setup":
        from antibody.pr import setup_repo

        print(asyncio.run(setup_repo(args.repo, Path("."))))
        print(f"Add ANTIBODY_PR_REPO={args.repo} to .env, then run: python -m antibody up")
    elif args.cmd == "models":
        _models()
    elif args.cmd == "bench":
        _bench(args.n, args.seed, args.models)
    elif args.cmd == "spike":
        if args.swarm:
            _swarm_spike(args.n)
            return
        from antibody import llm

        models = args.models.split(",") if args.models else [m.name for m in llm.chain()]
        if not models:
            raise SystemExit("No model in ANTIBODY_MODELS has a key in .env")
        for m in models:
            asyncio.run(spike(m, args.n))


if __name__ == "__main__":
    main()
