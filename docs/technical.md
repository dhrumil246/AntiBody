# Antibody — technical notes

## What runs where

```
traffic generator ──► proxy :8100 ──► live app :8101 (base) / :8102 (broken) / :8110+ (verified)
   (40 rps,              │ counters
    journeys +           ▼
    oracle)          detector ──► swarm (n agents, chain of models) ──► gauntlet ──► swap
                                                                       │
                                                                       ▼
                                                               runs/incidents/<id>.json
```

- **`shop/`** — FastAPI + SQLite shop (catalog, search, cart, checkout). Pure logic lives in
  `shop/pricing.py`; routes and storage in `shop/app.py` and `shop/db.py`.
- **`deploys/*.json`** — three legitimate feature changes (`gift_cards`, `wishlist`, `reviews`).
  Each is a list of exact-string edits against anchors in `shop/app.py`, and each ships with its
  own tests in `shop_tests/features/<feature>/`.
- **`antibody/mutate.py`** — AST mutation engine. Operators: `flip_compare`, `swap_arith`,
  `off_by_one`, `delete_stmt`, `drop_none_check`, `return_none`, `status_code`, `sql_clause`.
  A mutant is kept only if it compiles and its `Edit.old` snippet is unique in the file
  (context lines are widened until unique).
- **`antibody/inject.py`** — builds a deploy: applies a feature, then samples mutants until one
  fails at least one live-traffic check (or prevents startup) in a scratch process. Held-out and
  feature tests are never consulted here, so they remain an honest hidden check.
- **`antibody/traffic.py`** — eight journeys (`browse_search`, `cart_totals`, `bulk_discount`,
  `bad_qty`, `checkout`, `gift_card`, `wishlist`, `reviews`) and an independent oracle that
  restates the pricing rules without importing `shop`. Samples carry the journey and seed so a
  failed check can be replayed deterministically.
- **`antibody/detect.py`** — fires one incident when at least 3 failed samples land inside a
  1 s window. Connection errors (status 0) count; `log_tail` is attached.
- **`antibody/llm.py` / `antibody/swarm.py`** — the chain of free models (any
  OpenAI-compatible service, set in `ANTIBODY_MODELS`) and parallel agents. Each agent gets a different strategy hint, the failing samples, the log tail, and the
  live version's `shop/*.py` source. They never see tests, deploy metadata, or diffs.
  Output contract: `{"edits":[{"path","old","new"}]}`; code applies the edits and builds the diff.
- **`antibody/verify.py`** — the gauntlet (below).
- **`antibody/heal.py`** — orchestrator: deploy, detect, swarm, verify, swap or roll back,
  one more try on the last model of the chain when the swarm fails, evidence log, dashboard
  events.
- **`antibody/server.py` + `frontend/`** (built to `antibody/static/`) — React Incident Theater
  on :8000: hero, live theater, offline replay browser (`?replay=<id>`), demo mode (`?demo=1`).
  SSE events carry candidate diffs, gate reasons and brief failing samples so the UI can stream
  the swarm and gates as they happen.
- **`antibody/evidence.py` / `antibody/bench.py`** — evidence save/load/replay and the
  fast-vs-slow benchmark.

## The five gates

| gate | check |
|---|---|
| V1 | Edits apply cleanly and the patched app starts within 5 s. Forbidden paths (anything outside `shop/`) fail here before any code runs. |
| V2 | `shop_tests/public` passes (10 s timeout). |
| V3 | The captured failing journeys, replayed with the same seeds, now pass every invariant. |
| V4 | `shop_tests/features/<deployed feature>` passes — the patch keeps the feature instead of rolling it back. |
| V5 | `shop_tests/heldout` passes — the swarm never saw these tests. |

Candidates are verified as they arrive, up to 3 at a time; the first to pass all five gates wins
and traffic is switched to its process. Losing processes are stopped. Test files must be
unmodified after every pytest run (hash taken before any candidate code starts).

## Models

Every call goes through `llm.chain()`: the models in `ANTIBODY_MODELS` (`service:model`) whose
service has a key in `.env`. Calls made at the same time start at different models (round robin).
On 429 a model rests for the service's `retry-after` (30 s default), or an hour when the message
says the daily quota is used up; on 401/403/404 it rests an hour; on a timeout or a 5xx, 15 s.
A reply in the wrong shape only skips that model for this call. When every model rests, a call
waits up to `ANTIBODY_CHAIN_WAIT_SECONDS` for the first to be free, then gives up with the reason
for each. Models that think first get `reasoning_effort: low` (gpt-oss) or `none` (Gemini Flash).

Until December 2026 the swarm used Fireworks' `nexus` alias with thinking disabled
(`runs/spike.md` has those measurements).

## Replay and trust

`python -m antibody replay runs/incidents/` rebuilds base + feature + mutant for each saved
incident, applies the saved winning edits, and re-runs V1–V5 with no model calls. `antibody.llm`
is never imported on that path (covered by a test).

Evidence files are trusted input: replay executes the saved patches against local test suites.
Only replay evidence you have inspected or that came from this repo.

## Planted bugs and pull requests

- `GET /plant/<feature>` lists every mutation site the engine can make in that deploy (the
  same operators as random breaks) with the source the deploy ships. `POST /plant` takes a
  site id or a typed one-line edit in `shop/app.py` or `shop/pricing.py`. Typed edits must
  change the line and still compile. Either way the deploy is run against the traffic journeys
  first; if no journey fails, the server answers 422 with the reason and nothing ships.
- The agents get nothing extra for a planted bug: the same failing requests, log tail and
  current source.
- With `ANTIBODY_PR_REPO`, each deploy's shop is committed to `main` of that repo. A heal
  opens `antibody/fix-<incident>` with the winning edits and the postmortem as the PR body; an
  unhealed incident reverts `main` to the base shop and opens an issue. The PR record is saved
  in `runs/prs/<incident>.json`, and replays show the link.

## Running on Windows

- Subprocesses get a minimal environment; on Windows it must keep `SYSTEMROOT`, `WINDIR`,
  `TEMP` and `TMP`, or asyncio sockets fail with WinError 10106 (`runner.ENV_ALLOWLIST`).
- All source and evidence I/O is explicit UTF-8; the Windows default code page is not.
- Process start-up is slower than on macOS: one gauntlet takes about 3.7 s alone on a Windows
  laptop, so verification there adds several seconds to the heal times measured on macOS.

## Long-running demos

- Synthetic checkouts drain the shop's stock. Each live app starts from a fresh database, and
  while no incident is running Antibody tops up any product below 15 units back to 50 every
  five seconds, so a demo left open for an hour stays healthy.
- After a heal the winning app keeps serving from a verifier port; the next swarm's verifier
  pool skips that port.

## Limitations

- Bug classes covered: logic, arithmetic, comparison, off-by-one, SQL clause, missing None
  check, wrong status code, deleted statement. Not covered: memory leaks, performance
  regressions, infrastructure, config or dependency breakage.
- One shop instance at a time; each deploy is built from the base app rather than stacked.
- The demo app has no auth or multi-tenancy (see README non-goals).
- Verification runs candidate code in a local subprocess; it is not a sandbox.
