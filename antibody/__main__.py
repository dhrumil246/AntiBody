import argparse
import asyncio
import os
import time

from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.fireworks.ai/inference/v1"
PROMPT = (
    "Write a concise Python function that validates a shopping cart, explaining each "
    "business rule it enforces. Keep going until you have written about 400 tokens."
)


async def _one(client, model: str, idx: int) -> dict:
    t0 = time.perf_counter()
    try:
        r = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": PROMPT}],
            max_tokens=400,
            temperature=0.2,
        )
        secs = time.perf_counter() - t0
        toks = r.usage.completion_tokens if r.usage else 0
        return {"i": idx, "ok": True, "tokens": toks, "secs": secs,
                "tok_s": toks / secs if secs else 0.0}
    except Exception as e:  # noqa: BLE001
        status = getattr(e, "status_code", None)
        return {"i": idx, "ok": False, "status": status, "secs": time.perf_counter() - t0,
                "err": f"{type(e).__name__}: {str(e)[:200]}"}


async def spike(model: str, n: int) -> dict:
    from openai import AsyncOpenAI

    key = os.environ.get("FIREWORKS_API_KEY")
    if not key:
        raise SystemExit("FIREWORKS_API_KEY is not set (put it in .env)")
    client = AsyncOpenAI(base_url=BASE_URL, api_key=key, timeout=60)
    single = await _one(client, model, 0)
    t0 = time.perf_counter()
    conc = await asyncio.gather(*(_one(client, model, i) for i in range(1, n + 1)))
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


def main() -> None:
    ap = argparse.ArgumentParser(prog="antibody")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("spike", help="measure latency and tokens/s on Fireworks models")
    sp.add_argument("--models", default=None, help="comma-separated; default: fast and slow from env")
    sp.add_argument("--n", type=int, default=int(os.environ.get("ANTIBODY_SWARM_N", 8)))
    args = ap.parse_args()

    if args.cmd == "spike":
        models = args.models.split(",") if args.models else [
            os.environ.get("ANTIBODY_FAST_MODEL", ""), os.environ.get("ANTIBODY_SLOW_MODEL", "")]
        models = [m for m in models if m]
        if not models:
            raise SystemExit("Set ANTIBODY_FAST_MODEL / ANTIBODY_SLOW_MODEL in .env")
        for m in models:
            asyncio.run(spike(m, args.n))


if __name__ == "__main__":
    main()
