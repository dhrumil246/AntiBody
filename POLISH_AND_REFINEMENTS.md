# Polish and refinements — next steps for the team

Where Antibody stands after the first build (measured numbers are in `runs/report/bench.md`
and `runs/incidents/`): 25–27 of 30 seeded incidents healed, median detect→verified-swap
around 2.6–3.0 s, 67/67 saved incidents replay offline, 43 tests passing.

This file lists concrete improvements in priority order. Each item names the files involved so
you can pick one up without re-reading the whole codebase.

## 1. Raise the heal rate (currently ~83–90%)

- **Escalation is off in benchmarks.** It only runs when `ANTHROPIC_API_KEY` is set, so the
  unhealed incidents were never sent to Nexus Auto. Run the benchmark with the key set and
  measure how many of the misses escalation recovers (`antibody/heal.py`).
- **Study the unhealed incidents.** Every miss is saved in `runs/incidents/` with each agent's
  edits and gate reasons. Look for patterns: did agents propose the right fix but the wrong
  context snippet (`old_not_unique`), or did they miss the root cause?
- **Prompt improvements from evidence, not guesses.** `prompts/agent.md` and the strategy hints
  in `antibody/swarm.py` are the levers. Keep the contract: agents still never see tests,
  deploy metadata, or diffs.
- **More than one escalation round.** Currently escalation is a single `auto` call. Let it
  carry the failing gate reasons from the swarm's best attempts.

## 2. Make the fast model's advantage visible and real

- In the benchmark the two router aliases finish similar-size (~50–75 token) replies in
  similar time. The ultra-fast advantage showed up on long outputs (212 vs 146 tok/s in
  `runs/spike.md`). Worth measuring: longer patches, multi-file fixes, or raising the number
  of agents and comparing aggregate throughput.
- `thinking: {"type": "disabled"}` is essential (see `runs/spike.md`); re-measure if Fireworks
  changes the router. Try per-strategy settings (e.g. a small reasoning budget for
  `boundary-values`).
- Record time-to-first-token as well as total call time in `runs/llm_calls.jsonl`.

## 3. Shave the detect→swap time

- **Detection:** 3 failures in 1 s is conservative. Lower `min_failures` or shrink the window
  and watch false positives on the unhealed/healthy runs.
- **Verification:** V2/V4/V5 each spawn a fresh pytest process (~0.3–0.6 s each). A long-lived
  pytest worker (or `pytest-xdist`-style in-process re-run) with a fresh `SHOP_DB` could cut
  the gauntlet below 0.5 s.
- **Hot spare:** keep a pre-started spare app process ready to take a candidate patch.
- **Traffic pacing:** `traffic_loop` currently paces journeys, not requests; expose real
  requests/s in the tick event (already shown on the dashboard) and use it in the benchmark
  report.

## 4. Widen bug coverage

Current operators live in `antibody/mutate.py`. Ideas, in order of value:

- More SQL mutations: swap `AND`/`OR`, change `ORDER BY` direction, drop `LIMIT`.
- Boundary shifts on comparisons in feature code (e.g. gift card floor).
- Mutants that span two lines (state bugs, wrong variable reused).
- LLM-written "plausible wrong" mutants (the spec mentioned this option) — still filtered by
  live traffic and never by held-out tests.
- Keep the equivalence filter strict: if live traffic can't see it, discard it.

## 5. Safer verification and isolation

- Run candidate apps and pytest in a sandbox (container or separate user with no network and a
  read-only test mount). Today candidate code runs in a local subprocess.
- Copy `shop_tests` to a per-run temp directory and point pytest at it, so the hash check is a
  second line of defence rather than the only one.
- Treat evidence files as trusted input (README already says so); consider signing them or
  adding a checksum manifest.

## 6. Product polish

- **Dashboard:** incident history chart (time-to-swap trend), per-agent latency and tok/s
  sparkline, keyboard shortcut for Break, replay button per incident that shows gate results
  side by side.
- **Break My App:** let the viewer pick a feature or bug class instead of pure random.
- **Proxy:** streaming responses, request timeouts per upstream, and a circuit breaker that
  stops sending traffic to an app that failed to start.
- **Multi-instance:** currently one live app at a time and every deploy is built from base
  (see the `ponytail:` comment in `antibody/heal.py`). Supporting stacked deploys or several
  apps behind one proxy would make it closer to a real staging environment.
- **Auth / multi-tenant** for the dashboard if it ever leaves localhost (the shop itself
  intentionally has none; see README non-goals).

## 7. Operations and reproducibility

- Pin dependency versions in `pyproject.toml` for reproducible builds.
- CI (GitHub Actions): run `pytest`, then `python -m antibody replay runs/incidents/` on every
  push. Replay needs no API key.
- Add a `make` or `uv run` task file for common commands.
- Store the model alias and served model id in every evidence file (partly done via
  `models`; add the served id per candidate call).
- Re-run the benchmark with a larger `n` and multiple seeds once the heal-rate work lands;
  keep `bench.md` regenerated rather than hand-edited.

## 8. Known constraints to keep in mind

- The Fireworks key is scoped to router aliases (`nexus`, `firerouter`, `auto`); direct
  `accounts/fireworks/...` ids return 403.
- Python 3.12 only; no new frontend framework.
- Every number in README/video must come from `runs/` evidence — regenerate the benchmark
  before quoting new figures.
