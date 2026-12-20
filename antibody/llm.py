import asyncio
import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.fireworks.ai/inference/v1"
CALLS_LOG = Path("runs/llm_calls.jsonl")
MAX_TOKENS = 4096
# The ultra-fast model thinks by default (thousands of reasoning tokens, several seconds).
# Disabling thinking cuts a call to ~1.5 s with zero reasoning tokens and a clean JSON reply.
DISABLE_THINKING = os.environ.get("ANTIBODY_DISABLE_THINKING", "1") == "1"


def _record(model: str, tokens: int, secs: float) -> None:
    CALLS_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": time.time(), "model": model, "tokens": tokens,
             "seconds": round(secs, 3), "tok_s": round(tokens / secs, 1) if secs else 0.0}
    with CALLS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


async def complete(model: str, system: str, user: str, *, extra_headers: dict | None = None,
                   timeout: float = 20.0) -> tuple[str, int, float]:
    """One chat completion on Fireworks. Returns (text, completion tokens, seconds)."""
    from openai import AsyncOpenAI

    key = os.environ.get("FIREWORKS_API_KEY", "")
    client = AsyncOpenAI(base_url=BASE_URL, api_key=key, timeout=timeout, max_retries=0)
    t0 = time.perf_counter()
    kwargs = {}
    if DISABLE_THINKING and model != "auto":
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    r = await client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        max_tokens=MAX_TOKENS,
        temperature=0.3,
        extra_headers=extra_headers or {},
        **kwargs,
    )
    secs = time.perf_counter() - t0
    text = ""
    if r.choices:
        msg = r.choices[0].message
        text = msg.content or getattr(msg, "reasoning_content", None) or ""
    tokens = r.usage.completion_tokens if r.usage else 0
    _record(model, tokens, secs)
    return text, tokens, secs


class FakeLLM:
    """Test double. replies: list of str | Exception | callable(system, user) | (reply, delay)."""

    def __init__(self, replies: list | None = None, delay: float = 0.0):
        self.replies = list(replies or [])
        self.delay = delay
        self.calls: list[dict] = []

    async def complete(self, model: str, system: str, user: str, *,
                       extra_headers: dict | None = None, timeout: float = 20.0):
        idx = len(self.calls)
        self.calls.append({"model": model, "system": system, "user": user,
                           "extra_headers": extra_headers})
        reply = self.replies[idx] if idx < len(self.replies) else (self.replies[-1] if self.replies else "")
        delay = self.delay
        if isinstance(reply, tuple):
            reply, delay = reply
        if delay:
            await asyncio.sleep(delay)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(system, user)
        return reply, 100, delay or 0.1
