# Product

<!-- impeccable:product-schema 1 -->

> Inferred from the README, docs/technical.md, saved evidence and the owner's chat brief (Dec 20, 2026); not yet confirmed in an interview. Items marked *(inferred)* should be checked.

## Platform

web

## Users

- Primary: hackathon judges watching a live demo or a short video. They decide in minutes whether the self-healing claim is real.
- Product audience named in the pitch: solo developers and 2–3 person startups that ship deploys at night with no on-call team.

## Product Purpose

Antibody is an immune system for a deploy. It watches live traffic against business invariants, detects a bug a new feature shipped, has a swarm of eight fast agents write patches from failing requests and source only, proves a patch through five gates (including held-out tests the agents never saw), and hot-swaps it in front of traffic without rolling the feature back. Success: a viewer breaks the app (or plants their own bug) and watches it heal in seconds, then sees the evidence.

## Positioning

Rollback removes the feature you just shipped; Antibody keeps it. The proof is mechanical and replayable: every incident is saved as evidence and replays offline with matching gate results.

## Operating Context

- Run locally with `python -m antibody up`; the dashboard is on :8000, shown on a projector, a laptop at a judging table, or in a recorded demo video.
- Live breaks need a Fireworks key; offline replays and demo mode need none.
- Optional GitHub demo repo receives the buggy deploy commits and fix pull requests with postmortems.

## Capabilities and Constraints

- Bug classes: logic, arithmetic, comparison, off-by-one, SQL clause, missing None check, wrong status code, deleted statement, plus viewer-written single-line edits. Bugs live traffic cannot see are rejected.
- Not covered: memory leaks, performance regressions, infrastructure, config or dependency breakage; no auth or multi-tenancy; Python only; one live app at a time.
- Agents never see tests, deploy metadata or diffs.

## Brand Commitments

- Name: Antibody (wordmark ANTI + BODY, BODY in teal). Tagline: "Break it. Watch it heal."
- Colour meaning is product truth: teal = healthy, coral = infection/bug, green = verified/healed, amber = detection.

## Evidence on Hand

- `runs/report/bench.md`: 25/30 healed (fast model), 27/30 (standard), median detect→swap 2.62 s / 2.97 s.
- `runs/incidents/*.json`: 67 saved incidents, all replay offline.
- Every number shown in the UI must come from these files. Illustrative content (the "2am without Antibody" timeline) must be labelled as illustrative. *(inferred)*

## Product Principles

1. Prove, don't claim: show the mechanism working on real evidence.
2. Every number is measured; illustrative material is labelled.
3. The viewer can break it themselves, at random or with their own bug.
4. Honest failure: rollbacks and rejected bugs are shown, not hidden.
