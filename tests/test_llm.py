"""The chain of models, checked against small local servers that stand in for each service."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from antibody import llm, settings


def _reply(text: str) -> bytes:
    return json.dumps({"id": "1", "object": "chat.completion", "created": 1, "model": "m",
                       "choices": [{"index": 0, "finish_reason": "stop",
                                    "message": {"role": "assistant", "content": text}}],
                       "usage": {"prompt_tokens": 1, "completion_tokens": 2,
                                 "total_tokens": 3}}).encode()


def _stream(text: str) -> bytes:
    chunk = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m",
             "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]}
    return f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode()


@pytest.fixture
def services(monkeypatch, tmp_path):
    """Two services, a and b, on one local server. answers[name] says how each one answers."""
    seen: list[tuple[str, str, dict]] = []
    answers = {"a": "from a", "b": "from b"}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            service = self.path.split("/")[1]
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append((service, self.headers["authorization"], body))
            answer = answers[service]
            if isinstance(answer, int):
                payload = json.dumps({"error": {"message": f"error {answer}"
                                                + (" per day" if answer == 4290 else "")}}).encode()
                self.send_response(429 if answer == 4290 else answer)
                self.send_header("content-type", "application/json")
                if answer == 429:
                    self.send_header("retry-after", "1")
            else:
                payload = _stream(answer) if body.get("stream") else _reply(answer)
                self.send_response(200)
                self.send_header("content-type",
                                 "text/event-stream" if body.get("stream") else "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    for name in ("a", "b"):
        monkeypatch.setenv(f"{name.upper()}_BASE_URL", f"{base}/{name}/v1")
        monkeypatch.setenv(f"{name.upper()}_API_KEY", f"key-{name}")
    monkeypatch.setattr(settings, "MODELS", "a:model-1,b:gpt-oss-120b")
    monkeypatch.setattr(settings, "CHAIN_WAIT_S", 0)
    monkeypatch.setattr(llm, "CALLS_LOG", tmp_path / "calls.jsonl")
    yield seen, answers
    server.shutdown()
    server.server_close()


def test_each_service_gets_only_its_own_key_and_options(services):
    seen, _ = services
    asyncio.run(llm.complete("a:model-1", "s", "u"))
    asyncio.run(llm.complete("b:gpt-oss-120b", "s", "u"))
    (a, a_key, a_body), (b, b_key, b_body) = seen
    assert (a, a_key, a_body["model"]) == ("a", "Bearer key-a", "model-1")
    assert (b, b_key, b_body["model"]) == ("b", "Bearer key-b", "gpt-oss-120b")
    assert "reasoning_effort" not in a_body and b_body["reasoning_effort"] == "low"


def test_calls_at_the_same_time_spread_over_the_chain(services):
    seen, _ = services

    async def go():
        return await asyncio.gather(*(llm.complete("chain", "s", "u") for _ in range(4)))

    texts = sorted(t for t, _, _ in asyncio.run(go()))
    assert texts == ["from a", "from a", "from b", "from b"]


def test_a_busy_model_rests_and_the_next_one_answers(services):
    seen, answers = services
    answers["a"] = 429
    for _ in range(3):
        assert asyncio.run(llm.complete("chain", "s", "u"))[0] == "from b"
    assert [s for s, _, _ in seen].count("a") == 1  # asked once, then left to rest
    resting = {m["model"]: m for m in llm.status()}["a:model-1"]
    assert resting["resting_s"] >= 0 and resting["why"] == "too many calls, waiting"


def test_a_used_up_day_rests_for_an_hour(services):
    _, answers = services
    answers["a"] = 4290
    for _ in range(2):  # one of the two starts at a
        asyncio.run(llm.complete("chain", "s", "u"))
    assert {m["model"]: m for m in llm.status()}["a:model-1"]["resting_s"] > 3000


def test_when_every_model_is_out_the_call_says_why(services):
    _, answers = services
    answers.update(a=4290, b=401)
    with pytest.raises(llm.NoModel, match="free quota.*key was refused|key was refused.*free quota"):
        asyncio.run(llm.complete("chain", "s", "u"))


def test_a_reply_in_the_wrong_shape_goes_to_the_next_model(services):
    _, answers = services
    answers.update(a="Sure! Here is what I found", b='{"findings": []}')
    for _ in range(2):  # whichever model the call starts at, the JSON one answers
        assert asyncio.run(llm.complete_json("chain", "s", "u")) == '{"findings": []}'


def test_the_backup_is_the_last_model_and_is_asked_alone(services):
    seen, _ = services
    assert llm.backup_model() == "b:gpt-oss-120b"
    asyncio.run(llm.complete(llm.backup_model(), "s", "u", backup=True))
    assert [s for s, _, _ in seen] == ["b"]


def test_services_without_a_key_are_left_out(monkeypatch):
    monkeypatch.setattr(settings, "MODELS", "groq:x,gemini:y,nowhere:z")
    assert not llm.ready() and llm.backup_model() is None
    with pytest.raises(llm.NoModel, match="put a key"):
        asyncio.run(llm.complete("chain", "s", "u"))
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert [m.name for m in llm.chain()] == ["gemini:y"] and llm.services() == ["Google Gemini"]


def test_the_old_groq_backup_key_still_works(monkeypatch):
    monkeypatch.setattr(settings, "MODELS", "groq:x")
    monkeypatch.setenv("BACKUP_API_KEY", "old")
    monkeypatch.setenv("BACKUP_BASE_URL", "https://api.groq.com/openai/v1")
    assert [(m.name, m.key) for m in llm.chain()] == [("groq:x", "old")]
