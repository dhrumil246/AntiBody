# Model spike — 2026-12-17

Endpoint: `https://api.fireworks.ai/inference/v1` (OpenAI-compatible), prompt ~400 output tokens, temperature 0.2, `max_tokens=400`.

## Key scope finding

Direct Fireworks model ids (`accounts/fireworks/routers/deepseek-v4p1-flash-1214-ultrafast`, `accounts/fireworks/models/deepseek-v4p1-flash-1017`) return **403**: the Nexus-plan key only includes the Nexus router aliases and Claude/GPT/Gemini. Working aliases, and the model Fireworks reports it actually served:

| alias | served model | use |
|---|---|---|
| `nexus` | `deepseek-v4p1-flash-1214-ultrafast` | fast model (`ANTIBODY_FAST_MODEL`) |
| `auto` | `deepseek-v4p1-flash-1214-ultrafast` | escalation (`model="auto"`) |
| `firerouter` | `deepseek-v4p1-flash-1214` | normal-speed comparison (`ANTIBODY_SLOW_MODEL`) |

## Results

| model | single call tok/s | 8 concurrent: ok | 429s | wall | aggregate tok/s | per-call range |
|---|---|---|---|---|---|---|
| `nexus` (ultra-fast router) | 212 | 8/8 | 0 | 4.69 s | 682 | 85–274 tok/s, 1.46–4.69 s |
| `firerouter` (standard) | 146 | 8/8 | 0 | 4.28 s | 748 | 94–135 tok/s, 2.75–4.28 s |

- No 429s at 8 concurrent → `ANTIBODY_SWARM_N=8` stays.
- Served model includes `reasoning_content`; with `max_tokens=400` the visible `content` can be truncated by reasoning tokens.

## Swarm call tuning (live, 8 concurrent, full source prompt)

- Default thinking: ~2000–6000 reasoning tokens, 3.5–9 s, often hits the token cap with no `content`. `reasoning_effort` (`minimal`/`low`) and `enable_thinking: false` did not stop the reasoning loop.
- `thinking: {"type": "disabled"}` (request body): 0 reasoning tokens, **1.5–2.5 s per call**, ~50–75 completion tokens, clean JSON replies. 7/8 agents returned a parseable candidate in the live swarm run; 1 timed out at 20 s.
- The client sends `thinking: {"type": "disabled"}` by default (`ANTIBODY_DISABLE_THINKING=1`), except for `model="auto"`.
- Raw per-call numbers: see the spike run output (reproduce with `python -m antibody spike`).
