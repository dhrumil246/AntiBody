# Antibody — Break My App

> For solo devs with no on-call team: inject real bugs into a live app and watch a swarm of ultra-fast agents find, patch and verify each fix in seconds, without a rollback.

![Antibody demo mode — a real saved incident replaying with captions](docs/screenshots/demo.gif)

**180-char pitch:** Antibody is an immune system for solo devs' deploys: it catches bugs from live traffic, has 8 fast agents patch them, proves the fix through 5 gates, and hot-swaps in ~2.6s.

## Who it's for

A solo developer or a 2–3 person startup that ships a deploy at night. A new feature goes live
and, hidden in it, a bug. Today you debug for 30–60 minutes or roll back — which also removes
the feature you just shipped. Antibody watches live traffic, detects the failure from business
invariants, has a parallel swarm of agents on Fireworks' ultra-fast model propose patches from
logs and current source only, proves a patch through five gates (including tests the agents
never saw), and hot-swaps the patched app in front of traffic.

Demo mode: **Break My App** — one button injects a random real bug into a feature deploy and
you watch it heal.

## Headline numbers

Measured on the fast (`nexus`) and standard (`firerouter`) model aliases, 30 seeded incidents
each on the same deploys (`runs/report/bench.md`):

| model | healed | median ms to first candidate | median ms to verified swap | median detect→swap ms | failed / total requests |
|---|---|---|---|---|---|
| `nexus` (fast) | 25 / 30 (83%) | 2902 | 4174 | 2622 | 848 / 17,348 |
| `firerouter` (standard) | 27 / 30 (90%) | 2829 | 4764 | 2969 | 1,503 / 25,717 |

- Times are milliseconds from the start of the break; "detect→swap" subtracts detection time.
- Unhealed incidents are reported as-is in the table (no rollback-free heal means the proxy
  rolled back to the previous live version).
- Earlier live run of 5 breaks with the real model: 5/5 healed, median detect→swap 3,193 ms
  (`runs/incidents/`).
- All 67 saved incidents in `runs/incidents/` replay offline with matching gate results
  (`python -m antibody replay runs/incidents/`).
- The fast model's advantage shows up on long outputs: in the spike it served 212 tok/s vs
  146 tok/s single-call (8 concurrent: 682 vs 748 aggregate tok/s, zero 429s, `runs/spike.md`).
  With thinking disabled the swarm replies are ~50–75 tokens, so the two aliases finish in
  similar time here — the table above is the measured result, not an estimate.

## Quickstart

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv venv -p 3.12
uv pip install -e '.[dev]'
cp .env.example .env   # fill FIREWORKS_API_KEY, ANTIBODY_FAST_MODEL=nexus, ANTIBODY_SLOW_MODEL=firerouter
python -m antibody up
```

Open http://localhost:8000 and press **Break My App**.

- `/` — hero: the promise, live traffic, one button.
- `/?view=live` — the command center: traffic chart, "what users saw", 8 swarm lanes racing with streaming diffs, V1–V5 gates, hot-swap routing, winning diff, and a slow-motion replay of the last heal.
- `/?replay=<incident-id>` (or **Replays**) — replay any saved incident from `runs/incidents/` offline, no API key needed, with play/pause/scrub and 0.25×–2× speed.
- `/?demo=1` — kiosk/judge mode: auto-plays a scripted slow-motion incident and the proof numbers, offline.

![Antibody command center showing a healed incident](docs/screenshots/theater.png)

The dashboard is a React + Vite + Tailwind single-page app in `frontend/`, built into
`antibody/static/` (committed, so `python -m antibody up` needs no Node). To change the UI:

```bash
cd frontend
npm install
npm run dev      # hot-reload on :5173, proxied to the backend on :8000
npm run build    # writes the bundle to antibody/static/
npm test         # vitest: replay timeline + diff parsing
```

```bash
# benchmark: same seeded deploys on both models, writes runs/report/bench.md
python -m antibody bench --n 30 --seed 1 --models nexus,firerouter

# offline replay of saved evidence, no API key needed
python -m antibody replay runs/incidents/

# tests
pytest
pytest shop_tests/public shop_tests/heldout
(cd frontend && npm test)
```

## Architecture

```
traffic generator ──► proxy :8100 ──► live app :8101 (base) / :8102 (broken) / :8110+ (verified)
   journeys +            │ counters
   oracle                ▼
                     detector ──► swarm on Fireworks ──► five-gate verifier ──► hot-swap
                                                              │
                                                              ▼
                                                     runs/incidents/<id>.json
```

1. **Target app** (`shop/`): FastAPI + SQLite shop — catalog, search, cart, checkout.
2. **Feature deploys** (`deploys/`): `gift_cards`, `wishlist`, `reviews` — each with its own
   tests in `shop_tests/features/`.
3. **Mutation engine** (`antibody/mutate.py`): AST operators (`flip_compare`, `swap_arith`,
   `off_by_one`, `delete_stmt`, `drop_none_check`, `return_none`, `status_code`, `sql_clause`).
   A mutant is kept only if live traffic actually fails on it (checked in a scratch process);
   held-out tests never pick bugs.
4. **Traffic + oracle** (`antibody/traffic.py`): 8 journeys at 40 rps; invariants recomputed
   independently of `shop` (`line_total`, `subtotal`, `discount`, `tax`, `total`,
   `search_filter`, `search_sorted`, `stock_decrement`, `order_total`, `gift_floor`,
   `wishlist_unique`, `review_avg`).
5. **Detector** (`antibody/detect.py`): fires once on ≥ 3 failed samples in a 1 s window,
   attaching up to 8 distinct failures and the app log tail (connection errors count).
6. **Swarm** (`antibody/swarm.py`): 8 parallel agents with different strategy hints. They see
   failing requests, log tail and live `shop/*.py` only — never the diff, git history, deploy
   metadata, or tests. They reply `{"edits":[{"path","old","new"}]}`; code applies the edits
   and builds the diff.
7. **Verifier** (`antibody/verify.py`): gates V1–V5, up to 3 candidates verified concurrently,
   first to pass wins.
8. **Orchestrator** (`antibody/heal.py`): deploy, detect, swarm, verify, swap or roll back,
   escalation via Nexus Auto (`model="auto"`, when `ANTHROPIC_API_KEY` is set), evidence log.
9. **Frontend** (`frontend/` React app, built to `antibody/static/`; API in `antibody/server.py`):
   hero, live Incident Theater (traffic chart, what users saw, swarm lanes with streaming
   candidate diffs, V1–V5 gates, hot-swap traffic routing, winning diff, slow-motion replay),
   offline replay browser over saved evidence, and `?demo=1` kiosk mode.
10. **Replay + benchmark** (`antibody/evidence.py`, `antibody/bench.py`).

### The five gates

| gate | check |
|---|---|
| V1 | Edits apply cleanly and the patched app starts (5 s). Edits outside `shop/` are rejected before any gate runs. |
| V2 | Public test suite passes. |
| V3 | The captured failing journeys, replayed with the same seeds, now pass every invariant. |
| V4 | The deployed feature's tests pass — a patch that deletes the feature fails here (beats rollback). |
| V5 | Held-out tests the swarm never saw pass. |

## Bug classes covered and non-goals

Covered: logic, arithmetic, comparison, off-by-one, SQL clause, missing None check, wrong
status code, deleted statement.

Not covered: memory leaks, performance regressions, infrastructure failures, config or
dependency breakage. Also out of scope: production hardening, auth, multi-tenancy, a real
deploy pipeline, languages other than Python.

## Models

The Fireworks key used is scoped to the Nexus router aliases:

- swarm (fast): `nexus` → served as `deepseek-v4p1-flash-1214-ultrafast`
- comparison (standard): `firerouter` → served as `deepseek-v4p1-flash-1214`
- escalation: `auto` (Nexus Auto)

The ultra-fast model reasons by default; the client sends `thinking: {"type": "disabled"}` for
swarm calls (see `runs/spike.md`).

## How Nexus was used

- The whole project was built in `nexus claude` sessions routed through Nexus Auto, with every
  commit made from those sessions.
- The swarm runs on Fireworks' ultra-fast open model through the Fireworks key tied to the
  builder's Nexus account.
- Escalation uses Nexus Auto (`model="auto"`) with the builder's own Anthropic key when set.

## Evidence and trust

`runs/incidents/*.json` holds every incident: deploy edits, mutant, failing samples, every
candidate's edits, every gate report, timings, request counts and model ids. Every number in
this README comes from `runs/report/bench.md` and `runs/incidents/`.

Evidence files are trusted input: `replay` applies saved patches and runs local test suites, so
only replay evidence from this repo or that you have inspected.

## Prior work and AI assistance

- Prior inspiration: **Aayam**, our earlier Innodata hackathon project. Its ideas — mutants,
  equivalence filtering by observable failure, held-out tests, model-writes-edits/code-writes-
  diffs, offline replay — are reused as ideas; no Aayam code is used. All code here was written
  new on Dec 17–20, 2026.
- AI assistance: built with Claude Code routed through Fireworks Nexus. No AI voiceover in the
  demo video.

See `docs/technical.md` for deeper notes.
