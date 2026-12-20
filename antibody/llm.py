import asyncio
import json
import os
import time
from pathlib import Path

from antibody import settings

BASE_URL = settings.AI_URL
# Second try when no agent finds a fix: any OpenAI-compatible service, Groq unless set otherwise.
BACKUP_URL = "https://api.groq.com/openai/v1"
BACKUP_MODEL = "openai/gpt-oss-120b"
# Groq's free plan counts the prompt plus this against a small limit per minute.
BACKUP_MAX_TOKENS = 2048
CALLS_LOG = Path("runs/llm_calls.jsonl")
MAX_TOKENS = settings.MAX_TOKENS
# The ultra-fast model thinks by default (thousands of reasoning tokens, several seconds).
# Disabling thinking cuts a call to ~1.5 s with zero reasoning tokens and a clean JSON reply.
DISABLE_THINKING = os.environ.get("ANTIBODY_DISABLE_THINKING", "1") == "1"


def _record(model: str, tokens: int, secs: float) -> None:
    CALLS_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": time.time(), "model": model, "tokens": tokens,
             "seconds": round(secs, 3), "tok_s": round(tokens / secs, 1) if secs else 0.0}
    with CALLS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def backup_model() -> str | None:
    """The backup model, or None when no backup key is set."""
    if not os.environ.get("BACKUP_API_KEY"):
        return None
    return os.environ.get("BACKUP_MODEL") or BACKUP_MODEL


async def complete(model: str, system: str, user: str, *, backup: bool = False,
                   timeout: float = 20.0) -> tuple[str, int, float]:
    """One chat completion on Fireworks, or on the backup service.

    Returns (text, completion tokens, seconds)."""
    from openai import AsyncOpenAI

    key = os.environ.get("BACKUP_API_KEY" if backup else "FIREWORKS_API_KEY", "")
    url = (os.environ.get("BACKUP_BASE_URL") or BACKUP_URL) if backup else BASE_URL
    client = AsyncOpenAI(base_url=url, api_key=key, timeout=timeout, max_retries=0)
    t0 = time.perf_counter()
    kwargs = {}
    if backup:
        if "gpt-oss" in model:  # it always reasons; keep that short so the answer fits
            kwargs["extra_body"] = {"reasoning_effort": "low"}
    elif DISABLE_THINKING:
        kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
    r = await client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        max_tokens=BACKUP_MAX_TOKENS if backup else MAX_TOKENS,
        temperature=0.3,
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


class NotJson(ValueError):
    """The reply started as prose, or did not start in time."""


async def complete_json(model: str, system: str, user: str, *, timeout: float = settings.REPLY_S,
                        first: float = settings.FIRST_WORD_S) -> str:
    """A reply that must be one JSON object, given up as soon as it can't be.

    Even with thinking off, the fast model sometimes thinks aloud until it runs out of tokens
    (30 s, no answer), or waits in a queue. Asking again takes about 2 s."""
    from openai import AsyncOpenAI

    t0 = time.perf_counter()
    text, tokens = "", 0
    client = AsyncOpenAI(base_url=BASE_URL, api_key=os.environ.get("FIREWORKS_API_KEY", ""),
                         timeout=timeout, max_retries=0)
    try:
        async with client, asyncio.timeout(first) as limit:
            stream = await client.chat.completions.create(
                model=model, max_tokens=MAX_TOKENS, temperature=0.3, stream=True,
                stream_options={"include_usage": True},
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                extra_body={"thinking": {"type": "disabled"}} if DISABLE_THINKING else {})
            async with stream:
                async for chunk in stream:
                    tokens = chunk.usage.completion_tokens if chunk.usage else tokens
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta
                    if not text.strip():
                        text = ""
                    text += delta.content or ""
                    start = text.strip()
                    if (start and start[0] not in "{`") or getattr(delta, "reasoning_content", None):
                        raise NotJson("The reply was not in the expected format.")
                    if start:
                        limit.reschedule(asyncio.get_running_loop().time()
                                         + max(0.0, timeout - (time.perf_counter() - t0)))
    except TimeoutError:
        raise NotJson("The model took too long to answer.") from None
    _record(model, tokens, time.perf_counter() - t0)
    return text


class FakeLLM:
    """Test double. replies: list of str | Exception | callable(system, user) | (reply, delay)."""

    def __init__(self, replies: list | None = None, delay: float = 0.0):
        self.replies = list(replies or [])
        self.delay = delay
        self.calls: list[dict] = []

    async def complete_json(self, model: str, system: str, user: str, **_) -> str:
        return (await self.complete(model, system, user))[0]

    async def complete(self, model: str, system: str, user: str, *,
                       backup: bool = False, timeout: float = 20.0):
        idx = len(self.calls)
        self.calls.append({"model": model, "system": system, "user": user,
                           "backup": backup})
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
