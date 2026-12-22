"""Every AI call goes through a chain of models on free services.

ANTIBODY_MODELS lists them in order, each as service:model. A call goes to the first model that is
free to answer; when one runs out of its free quota, is slow or broken, it rests and the call moves
on to the next one. Calls made at the same time start at different places in the chain, so eight
agents spread over every service instead of using up one of them in a few seconds.

A service is used only when its key is in .env. Any OpenAI-compatible service works: give it a
name in ANTIBODY_MODELS and set NAME_BASE_URL and NAME_API_KEY.
"""
import asyncio
import contextvars
import itertools
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from antibody import settings

CALLS_LOG = Path("runs/llm_calls.jsonl")
MAX_TOKENS = settings.MAX_TOKENS

# Known services: where they answer and which key they take. NAME_BASE_URL in .env overrides the
# address, and a service not listed here only needs NAME_BASE_URL and NAME_API_KEY.
SERVICES = {
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "cerebras": ("https://api.cerebras.ai/v1", "CEREBRAS_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "github": ("https://models.github.ai/inference", "GITHUB_MODELS_TOKEN"),
    "fireworks": ("https://api.fireworks.ai/inference/v1", "FIREWORKS_API_KEY"),
    # Open models on this PC (ollama.com). Needs no key and never runs out.
    "ollama": ("http://localhost:11434/v1", ""),
}
NAMES = {"groq": "Groq", "cerebras": "Cerebras", "gemini": "Google Gemini", "openrouter": "OpenRouter",
         "mistral": "Mistral", "github": "GitHub Models", "fireworks": "Fireworks AI",
         "ollama": "Ollama on this PC"}

# How long a model rests after each kind of trouble, in seconds.
REST_BUSY = 30        # too many calls this minute
REST_QUOTA = 3600     # free quota for the day used up
REST_BROKEN = 3600    # wrong key, or the service no longer has this model
REST_SLOW = 15        # timed out, or the service had a problem


@dataclass
class Model:
    service: str
    model: str
    url: str
    key: str
    resting_until: float = 0.0
    why: str = ""

    @property
    def name(self) -> str:
        return f"{self.service}:{self.model}"

    def rest(self, seconds: float, why: str) -> None:
        self.resting_until = time.monotonic() + seconds
        self.why = why

    def free(self) -> bool:
        return time.monotonic() >= self.resting_until


class NoModel(RuntimeError):
    """No model in the chain can answer."""


class NotJson(ValueError):
    """The reply started as prose, or did not start in time."""


_models: dict[str, Model] = {}  # by name, so rests last between calls
_turn = itertools.count()
_answered_by: contextvars.ContextVar[str] = contextvars.ContextVar("answered_by", default="")


def _service(name: str) -> tuple[str, str]:
    """(address, key) for a service, from .env first."""
    url, key_name = SERVICES.get(name, ("", ""))
    prefix = re.sub(r"\W", "_", name).upper()
    url = os.environ.get(f"{prefix}_BASE_URL") or url
    key = os.environ.get(key_name or f"{prefix}_API_KEY", "")
    if name == "groq" and not key and "groq" in (os.environ.get("BACKUP_BASE_URL") or "groq"):
        key = os.environ.get("BACKUP_API_KEY", "")  # the old name for the Groq key
    if name == "ollama" and url:
        key = key or "ollama"
    return url, key


def chain() -> list[Model]:
    """Every model in ANTIBODY_MODELS whose service has an address and a key, in order."""
    out = []
    for entry in settings.MODELS.split(","):
        service, _, model = (part.strip() for part in entry.strip().partition(":"))
        if not service or not model:
            continue
        url, key = _service(service)
        if not url or not key:
            continue
        name = f"{service}:{model}"
        m = _models.get(name)
        if m is None or (m.url, m.key) != (url, key):
            m = _models[name] = Model(service, model, url, key)
        out.append(m)
    return out


def ready() -> bool:
    """True when at least one model can be asked."""
    return bool(chain())


def services() -> list[str]:
    """The names of the services in use, in chain order, for people to read."""
    return list(dict.fromkeys(NAMES.get(m.service, m.service) for m in chain()))


def answered_by() -> str:
    """The model that gave the last answer in this task."""
    return _answered_by.get()


def backup_model() -> str | None:
    """The last model in the chain, for one more try; None with fewer than two models."""
    models = chain()
    return models[-1].name if len(models) > 1 else None


def status() -> list[dict]:
    """Every model in the chain and whether it is resting."""
    now = time.monotonic()
    return [{"model": m.name, "resting_s": max(0, round(m.resting_until - now)), "why": m.why}
            for m in chain()]


def _record(model: str, tokens: int, secs: float) -> None:
    CALLS_LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": time.time(), "model": model, "tokens": tokens,
             "seconds": round(secs, 3), "tok_s": round(tokens / secs, 1) if secs else 0.0}
    with CALLS_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def _options(m: Model) -> dict:
    """Extra request options so a model that thinks first keeps it short and answers in time."""
    name = m.model.lower()
    if "gpt-oss" in name:
        return {"reasoning_effort": "low"}
    if m.service == "gemini" and "2.5" in name:
        return {"reasoning_effort": "none" if "flash" in name else "low"}
    if m.service == "fireworks":
        return {"thinking": {"type": "disabled"}}
    return {}


def _rest_after(m: Model, e: Exception) -> None:
    """Rest a model for as long as its trouble is likely to last."""
    from openai import (APIConnectionError, APIStatusError, APITimeoutError, AuthenticationError,
                        NotFoundError, PermissionDeniedError, RateLimitError)

    text = str(e).lower()
    if isinstance(e, RateLimitError):
        if any(w in text for w in ("per day", "daily", "quota", "credits", "insufficient")):
            m.rest(REST_QUOTA, "free quota for the day used up")
            return
        wait = float(REST_BUSY)
        try:
            wait = min(600.0, max(1.0, float(e.response.headers.get("retry-after", wait))))
        except (TypeError, ValueError, AttributeError):
            pass
        m.rest(wait, "too many calls, waiting")
    elif isinstance(e, (AuthenticationError, PermissionDeniedError)):
        m.rest(REST_BROKEN, "the key was refused")
    elif isinstance(e, NotFoundError):
        m.rest(REST_BROKEN, "the service has no such model")
    elif isinstance(e, (APITimeoutError, APIConnectionError, TimeoutError)):
        m.rest(REST_SLOW, "did not answer in time")
    elif isinstance(e, APIStatusError) and e.status_code >= 500:
        m.rest(REST_SLOW, f"service error {e.status_code}")
    # Anything else (a reply in the wrong shape, a prompt too long for this model) only skips it.


def _order(model: str, backup: bool) -> list[Model]:
    """Which models to try, in order, for one call."""
    models = chain()
    if not models:
        raise NoModel("No AI model can be used: put a key for at least one service in .env "
                      "(see ANTIBODY_MODELS in .env.example).")
    named = [m for m in models if m.name == model]
    if named:  # one model asked for by name: the backup try, or a speed test
        return named
    if backup:
        return models[::-1]
    start = next(_turn) % len(models)
    return models[start:] + models[:start]


async def _through_chain(model: str, backup: bool, ask):
    """Run ask(model) on each model in turn until one answers, waiting a while if all rest."""
    order = _order(model, backup)
    deadline = time.monotonic() + settings.CHAIN_WAIT_S
    skipped: set[str] = set()  # failed this call without resting: asking again won't help
    last: Exception | None = None
    while True:
        for m in order:
            if m.name in skipped or not m.free():
                continue
            try:
                result = await ask(m)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - try the next model
                _rest_after(m, e)
                if m.free():
                    skipped.add(m.name)
                last = e
                continue
            _answered_by.set(m.name)
            return result
        waiting = [m.resting_until for m in order if m.name not in skipped and not m.free()]
        if not waiting or min(waiting) > deadline:
            break
        await asyncio.sleep(max(0.2, min(waiting) - time.monotonic()))
    if isinstance(last, NotJson) and len(order) == 1:
        raise last
    why = "; ".join(f"{m.name}: {m.why}" for m in order if m.why and not m.free())
    raise NoModel("No model in the chain could answer"
                  + (f" ({why[:300]})." if why else f": {str(last)[:200]}"))


async def complete(model: str, system: str, user: str, *, backup: bool = False,
                   timeout: float = 20.0) -> tuple[str, int, float]:
    """One chat completion from the first model in the chain that answers.

    model is a label, or one service:model from the chain to ask only that one.
    Returns (text, completion tokens, seconds)."""
    from openai import AsyncOpenAI

    async def ask(m: Model):
        t0 = time.perf_counter()
        async with AsyncOpenAI(base_url=m.url, api_key=m.key, timeout=timeout,
                               max_retries=0) as client:
            r = await client.chat.completions.create(
                model=m.model, max_tokens=MAX_TOKENS, temperature=0.3,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                extra_body=_options(m))
        secs = time.perf_counter() - t0
        text = ""
        if r.choices:
            text = r.choices[0].message.content or ""
        if not text.strip():
            raise NotJson("The model gave an empty answer.")
        tokens = r.usage.completion_tokens if r.usage else 0
        _record(m.name, tokens, secs)
        return text, tokens, secs

    return await _through_chain(model, backup, ask)


async def complete_json(model: str, system: str, user: str, *, timeout: float = settings.REPLY_S,
                        first: float = settings.FIRST_WORD_S) -> str:
    """A reply that must be one JSON object, given up as soon as it can't be.

    A model that starts with prose, or says nothing within `first` seconds, is dropped for this
    call and the next model in the chain is asked; that is faster than waiting it out."""
    from openai import AsyncOpenAI

    async def ask(m: Model):
        t0 = time.perf_counter()
        text, tokens = "", 0
        client = AsyncOpenAI(base_url=m.url, api_key=m.key, timeout=timeout, max_retries=0)
        try:
            async with client, asyncio.timeout(first) as limit:
                stream = await client.chat.completions.create(
                    model=m.model, max_tokens=MAX_TOKENS, temperature=0.3, stream=True,
                    stream_options={"include_usage": True},
                    messages=[{"role": "system", "content": system},
                              {"role": "user", "content": user}],
                    extra_body=_options(m))
                async with stream:
                    async for chunk in stream:
                        tokens = chunk.usage.completion_tokens if chunk.usage else tokens
                        if not chunk.choices:
                            continue
                        text += chunk.choices[0].delta.content or ""
                        start = text.strip()
                        if not start:
                            text = ""  # thinking first, or blank lines: wait for the answer
                            continue
                        if start[0] not in "{`":
                            raise NotJson("The reply was not in the expected format.")
                        limit.reschedule(asyncio.get_running_loop().time()
                                         + max(0.0, timeout - (time.perf_counter() - t0)))
        except TimeoutError:
            raise NotJson("The model took too long to answer.") from None
        if not text.strip():
            raise NotJson("The model gave an empty answer.")
        _record(m.name, tokens, time.perf_counter() - t0)
        return text

    return await _through_chain(model, False, ask)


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
