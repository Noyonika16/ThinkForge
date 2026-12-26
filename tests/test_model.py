import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from langchain_openai import ChatOpenAI

import agents


@pytest.fixture
def requests_seen(monkeypatch):
    """A local stand-in for OpenRouter that records what the app sends."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            body = json.dumps({
                "id": "1", "object": "chat.completion", "created": 1, "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop",
                             "message": {"role": "assistant", "content": "ok"}}],
            }).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.setattr(agents, "ChatOpenAI", lambda **kw: ChatOpenAI(
        **{**kw, "base_url": f"http://127.0.0.1:{server.server_port}"},
        http_client=httpx.Client(trust_env=False),
    ))
    agents.get_llm.cache_clear()
    yield seen
    agents.get_llm.cache_clear()
    server.shutdown()


def test_backup_models_are_sent(requests_seen, monkeypatch):
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    assert agents.get_llm().invoke("hi").content == "ok"
    first, *backups = agents.DEFAULT_MODELS.split(",")
    assert requests_seen[0]["model"] == first
    assert requests_seen[0]["models"] == backups


def test_model_can_be_set_in_env(requests_seen, monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "my/model")
    agents.get_llm().invoke("hi")
    assert requests_seen[0]["model"] == "my/model"
    assert "models" not in requests_seen[0]
