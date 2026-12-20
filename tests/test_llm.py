"""Each service must only ever get its own key, checked against a small local server."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from antibody import llm


@pytest.fixture
def service(monkeypatch, tmp_path):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen.append((self.headers["authorization"], body))
            reply = json.dumps({"id": "1", "object": "chat.completion", "created": 1, "model": "m",
                                "choices": [{"index": 0, "finish_reason": "stop",
                                             "message": {"role": "assistant", "content": "ok"}}],
                                "usage": {"prompt_tokens": 1, "completion_tokens": 2,
                                          "total_tokens": 3}}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setattr(llm, "BASE_URL", url)
    monkeypatch.setattr(llm, "CALLS_LOG", tmp_path / "calls.jsonl")
    monkeypatch.setenv("BACKUP_BASE_URL", url)
    monkeypatch.setenv("FIREWORKS_API_KEY", "main-key")
    monkeypatch.setenv("BACKUP_API_KEY", "backup-key")
    yield seen
    server.shutdown()
    server.server_close()


def test_each_service_gets_its_own_key_and_options(service):
    assert asyncio.run(llm.complete("nexus", "s", "u"))[:2] == ("ok", 2)
    asyncio.run(llm.complete("openai/gpt-oss-120b", "s", "u", backup=True))
    (main_key, main), (backup_key, backup) = service
    assert main_key == "Bearer main-key" and "reasoning_effort" not in main
    assert backup_key == "Bearer backup-key" and "thinking" not in backup
    assert backup["reasoning_effort"] == "low" and backup["max_tokens"] == 2048


def test_no_key_means_no_backup(monkeypatch):
    monkeypatch.setenv("BACKUP_API_KEY", "")
    assert llm.backup_model() is None
