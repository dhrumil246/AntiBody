# Antibody — Break My App

> For solo devs with no on-call team: inject real bugs into a live app and watch a swarm of ultra-fast agents find, patch and verify each fix in seconds, without a rollback.

![Antibody replaying a real saved incident in slow motion: the bug infects the cell, agent cursors find the line, the patch is spliced in and the cell heals](docs/screenshots/demo.gif)

**180-char pitch:** Antibody is an immune system for solo devs' deploys: it catches bugs from live traffic, has 8 fast agents patch them, proves the fix through 5 gates, and hot-swaps in ~2.6s.

## Who it's for

A solo developer or a 2–3 person startup that ships a deploy at night. A new feature goes live
and, hidden in it, a bug. Today you debug for 30–60 minutes or roll back — which also removes
the feature you just shipped. Antibody watches live traffic, detects the failure from business
invariants, has a parallel swarm of agents on Fireworks' ultra-fast model propose patches from
logs and current source only, proves a patch through five gates (including tests the agents
never saw), and hot-swaps the patched app in front of traffic.

Demo mode: **Break My App** — one button injects a random real bug into a feature deploy and
you watch it heal. Or **plant your own bug**: click any line of the deploy's code, pick a
mutation or type your own change, and Antibody ships it in front of live traffic.

## What you see

- **Code surgery.** The deploy's real source with the bug line marked. Eight agent cursors
  read the file; each jumps to the line its patch touches, and the winning diff is spliced in
  when it passes the gates.
- **The immune system, in 3D.** The live app is a cell: traffic flows through it, the bug
  infects it, eight antibodies (one per agent) dock at the infection, and the winner's patch
  heals it. Driven by the real incident events (three.js / react-three-fiber).
- **What a customer sees.** A phone rendering the actual responses the traffic generator got
  back: the wrong total struck through, the right one beside it.
- **Traffic pulse.** An ECG of live requests per second that goes irregular while customers
  are hurt; optional sound (off by default).
- **Plant a bug.** Judges pick the bug. A bug live traffic would never notice is refused with a
  reason, because Antibody only heals bugs users can see.
- **Auto-PR with a postmortem.** With `ANTIBODY_PR_REPO` set, every deploy is committed to a
  real GitHub repo and every heal opens a pull request with the winning patch and a postmortem
  written from the evidence (timeline, what users saw, root cause, the five gates). An unhealed
  incident opens an issue instead.
- **Immune memory.** Every verified fix is remembered. When a similar failure appears again —
  same file, operator or failing invariant — the swarm is handed the prior winning patch as a
  hint (never the current diff or tests), and the theater shows which prior fixes were
  recalled and how closely they matched.
- **Proof on the card.** The winning outcome lists what each gate actually ran —
  `V2 6 passed in 0.24s`, `V3 5 samples replayed clean`, `V5 6 passed in 0.22s` — so the
  held-out check the agents never saw is visible, not just a green square.
- **2 AM, without and with Antibody.** A scroll-driven split screen on the landing page: an
  illustrative night of manual debugging (labelled as such) next to a measured saved incident.

![Plant a bug: pick a line of the deploy's code and a mutation, or write your own](docs/screenshots/plant.png)

## Headline numbers

Measured on the fast (`nexus`) and standard (`firerouter`) model aliases, 30 seeded incidents
each on the same deploys, twice: first on a Mac (`runs/report/bench-macos.md`), then on a
Windows laptop after fixing a verifier bug that turned most losing lanes away untested
(`runs/report/bench.md`):

| run | model | healed | median ms to first candidate | median ms to verified swap | median detect→swap ms | failed / total requests |
|---|---|---|---|---|---|---|
| Windows, latest | `nexus` (fast) | 28 / 30 (93%) | 7196 | 12982 | 7078 | 975 / 9,716 |
| Windows, latest | `firerouter` (standard) | 29 / 30 (97%) | 8162 | 13401 | 7609 | 797 / 9,362 |
| macOS, earlier | `nexus` (fast) | 25 / 30 (83%) | 2902 | 4174 | 2622 | 848 / 17,348 |
| macOS, earlier | `firerouter` (standard) | 27 / 30 (90%) | 2829 | 4764 | 2969 | 1,503 / 25,717 |

- The fix raised the heal rate to 57 of 60. Windows starts processes several times more
  slowly than macOS, and every gate starts Python processes, so the Windows times are longer.

- Times are milliseconds from the start of the break; "detect→swap" subtracts detection time.
- Unhealed incidents are reported as-is in the table (no rollback-free heal means the proxy
  rolled back to the previous live version).
- Earlier live run of 5 breaks with the real model: 5/5 healed, median detect→swap 3,193 ms
  (`runs/incidents/`).
- All 136 saved incidents in `runs/incidents/` replay offline with matching gate results (124 healed
  re-pass all five gates; 12 unhealed have no patch to re-check)
  (`python -m antibody replay runs/incidents/`).
- The fast model's advantage shows up on long outputs: in the spike it served 212 tok/s vs
  146 tok/s single-call (8 concurrent: 682 vs 748 aggregate tok/s, zero 429s, `runs/spike.md`).
  With thinking disabled the swarm replies are ~50–75 tokens, so the two aliases finish in
  similar time here — the table above is the measured result, not an estimate.

## Quickstart

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/). Works on macOS, Linux and Windows.

```bash
uv venv -p 3.12
uv pip install -e '.[dev]'
cp .env.example .env   # then add at least one free AI key, GROQ_API_KEY for example
python -m antibody up
```

On Windows (PowerShell): `copy .env.example .env`, then run `.venv\Scripts\python -m antibody up`.

Open http://localhost:8000, choose **Try the demo shop** and press **Break My App**. Without any AI key the app still
runs, but the swarm cannot write patches, so every break rolls back; the replays and
`/?demo=1` need no key.

**Optional: pull requests for every heal.** With the [GitHub CLI](https://cli.github.com/)
logged in:

```bash
python -m antibody pr-setup <you>/antibody-demo-shop   # creates a public repo holding the base shop
# then add ANTIBODY_PR_REPO=<you>/antibody-demo-shop to .env and restart `up`
```

- `/` — landing: the 3D immune system, the 2 AM split screen, the five gates and the benchmark receipts.
- `/?view=live` — the command center: code surgery, the 3D cell, the traffic pulse, the customer's phone, "what users saw", 8 swarm lanes with their diffs and V1–V5 gates, hot-swap routing, the outcome with its PR and postmortem, and a slow-motion replay. Keys: `B` breaks, `P` plants.
- `/?view=plant` — plant your own bug in any feature deploy.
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
npm test         # vitest: replay timeline, diff parsing, code-surgery and PR fields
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
   one more try on the last model of the chain when the swarm fails, evidence log.
9. **Frontend** (`frontend/` React app, built to `antibody/static/`; API in `antibody/server.py`):
   landing page (Lenis smooth scroll), live Incident Theater (code surgery, 3D immune scene,
   traffic pulse, customer phone, swarm lanes, V1–V5 gates, hot-swap routing, outcome,
   slow-motion replay), plant-a-bug, offline replay browser and `?demo=1` kiosk mode.
10. **Replay + benchmark** (`antibody/evidence.py`, `antibody/bench.py`).
11. **Plant a bug** (`antibody/plant.py`, `POST /plant`): the menu of real mutation sites in a
    deploy, plus typed edits (one line in `shop/app.py` or `shop/pricing.py`, must compile). A
    planted bug goes through the same visibility check as a random one.
12. **Pull requests and postmortems** (`antibody/pr.py`, `antibody/postmortem.py`): deploy
    commits, fix branches and `gh pr create`, with a markdown postmortem rendered from the
    evidence (no model call). `GET /incidents/<id>/postmortem` serves the same text.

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
deploy pipeline. The demo shop is Python only; workspaces read every language (below).

## How a workspace checks your code

Steps 2 and 3 run at the same time, and every model call goes through the chain of free models (below).

1. Plain code gets the new commits, draws the diagram and splits the changed files into small parts.
2. Agents (eight or more) read all parts at once, each part at least twice, and suggest bugs
   with a fix and a small test. A reply that starts as prose or stalls is dropped and asked again.
   A fix that does not match the code word for word goes back to a model once.
3. Meanwhile the packages are installed and the project's own tests run. If some fail, more
   agents look for the cause.
4. Fixes are tried together, each on a separate copy. Its test must not pass before the fix, and the
   project's own tests must not get worse, or the fix is thrown out.

If Docker is needed but not working, steps 1 and 2 still run. Their fixes are marked as not tested,
and the next check starts over.

| Files | Read by the agents | Fixes tested with |
|---|---|---|
| Python | yes | pytest |
| JavaScript, TypeScript | yes | Vitest, Jest or Node's test runner |
| Every other text file | yes | not tested, shown as a suggestion |

Never read: `.env` and other files that usually hold secrets, pictures, lock files, installed
packages and generated code.

## Models

Every AI call goes through a chain of models on free services, set in `ANTIBODY_MODELS` as
`service:model` (`antibody/llm.py`). Built in: Groq, Cerebras, Google Gemini, OpenRouter, Mistral,
GitHub Models, Fireworks and Ollama on your own PC; any other OpenAI-compatible service works with
`NAME_BASE_URL` and `NAME_API_KEY`. Only services with a key in `.env` are used.

- Calls made at the same time start at different models, so eight agents spread over every service.
- A model that is busy waits as long as the service asks (30 s if it doesn't say); one whose free
  quota for the day is used up, or whose key is refused, rests for an hour. The next model answers.
- When the swarm fails, the last model in the chain gets one more try on its own.
- `python -m antibody models` lists the chain and the missing keys without making any calls.

Until December 2026 the agents ran on Fireworks' `nexus` alias; the speed numbers above come from
that time.

## How Nexus was used

- The whole project was built in `nexus claude` sessions routed through Nexus Auto, with every
  commit made from those sessions.
- The swarm runs on Fireworks' ultra-fast open model through the Fireworks key tied to the
  builder's Nexus account.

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
