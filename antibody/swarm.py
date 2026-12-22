import asyncio
import time
from pathlib import Path
from typing import AsyncIterator

from antibody import llm as llm_mod
from antibody.edits import EditError, parse_edits
from antibody.types import Candidate, Incident

STRATEGIES = ["trace-first", "data-first", "invariant-first", "request-path-first",
              "minimal-diff", "recent-exception-first", "boundary-values", "type-and-none"]

STRATEGY_HINTS = {
    "trace-first": "Start from the failing check and trace the request path through the code that "
                   "produces the wrong value.",
    "data-first": "Start from the data: what is stored, what is computed, and where the stored "
                  "value diverges from the expected value.",
    "invariant-first": "State the business rule that broke in plain words, then find the one "
                       "expression that violates it.",
    "request-path-first": "Follow the HTTP handler for the failing request from the route to the "
                          "database and back.",
    "minimal-diff": "Assume the bug is a small local slip in one expression or statement; find the "
                    "single smallest change that restores the rule.",
    "recent-exception-first": "Read the log tail and the response status first; look for exceptions, "
                              "crash points, or wrong error codes.",
    "boundary-values": "Check comparisons, thresholds, and rounding against their boundary inputs.",
    "type-and-none": "Check None checks, missing rows, wrong types, and values that can be None or "
                     "zero.",
}

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "agent.md"


def _system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def build_prompt(incident: Incident, source: dict[str, str], strategy: str,
                 memories: list[dict[str, str]] | None = None) -> tuple[str, str]:
    """Build (system, user). source holds only the live version's shop/*.py files."""
    system = _system_prompt()
    parts = [f"Strategy hint: {strategy}. {STRATEGY_HINTS.get(strategy, '')}"]
    if memories:
        parts.append("\n## Immune memory — prior verified fixes for similar failures")
        parts.append("Hints from earlier incidents only. The current bug may differ: verify "
                     "against the failing checks and the current source before reusing anything.")
        for m in memories:
            parts.append(
                f"- {m.get('path')}:{m.get('line')} · {m.get('operator')} · "
                f"from {m.get('feature')} ({m.get('kind')}, incident {m.get('incident')})\n"
                f"  old: {str(m.get('old', ''))[:200]!r}\n"
                f"  new: {str(m.get('new', ''))[:200]!r}"
            )
    parts.append("\n## Failing live-traffic checks")
    for i, s in enumerate(incident.samples, 1):
        parts.append(
            f"{i}. journey={s.journey} invariant={s.invariant}\n"
            f"   request: {s.method} {s.path} body={s.body}\n"
            f"   status={s.status} detail={s.detail}\n"
            f"   response: {s.response[:600]}"
        )
    parts.append("\n## App log (tail)\n" + (incident.log_tail or "(empty)"))
    parts.append("\n## Current source")
    for path in sorted(source):
        if not path.startswith("shop/") or not path.endswith(".py"):
            continue
        parts.append(f"### {path}\n```python\n{source[path]}\n```")
    return system, "\n".join(parts)


async def _run_agent(idx: int, strategy: str, incident: Incident, source: dict[str, str],
                     model: str, llm, memories: list[dict[str, str]] | None = None) -> Candidate:
    name = f"agent-{idx + 1}"
    system, user = build_prompt(incident, source, strategy, memories)
    started = time.time()
    tokens = 0
    try:
        text, tokens, _ = await llm.complete(model, system, user, timeout=20.0)
        model = getattr(llm, "answered_by", lambda: "")() or model
        edits = parse_edits(text)
        return Candidate(agent=name, model=model, edits=edits, started=started,
                         finished=time.time(), tokens=tokens, error=None)
    except EditError as e:
        return Candidate(agent=name, model=model, edits=[], started=started,
                         finished=time.time(), tokens=tokens, error=e.reason)
    except Exception as e:  # noqa: BLE001 - timeout, 429, network
        return Candidate(agent=name, model=model, edits=[], started=started,
                         finished=time.time(), tokens=tokens,
                         error=f"{type(e).__name__}: {str(e)[:200]}")


async def run_swarm(incident: Incident, source: dict[str, str], model: str, n: int,
                    llm=llm_mod, memories: list[dict[str, str]] | None = None) -> AsyncIterator[Candidate]:
    tasks = [
        asyncio.create_task(_run_agent(i, STRATEGIES[i % len(STRATEGIES)], incident, source,
                                       model, llm, memories))
        for i in range(n)
    ]
    try:
        for fut in asyncio.as_completed(tasks):
            yield await fut
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
