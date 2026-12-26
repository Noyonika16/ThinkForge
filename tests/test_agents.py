import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import openai
import pytest
from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

import agents


@pytest.fixture
def router(monkeypatch):
    """A local stand-in for OpenRouter: replies come from .replies as (status, text)."""
    class Router(BaseHTTPRequestHandler):
        replies, seen = [], []

        def log_message(self, *args):
            pass

        def do_POST(self):
            self.seen.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            status, text = self.replies.pop(0)
            self.send_response(status)
            if status == 200:
                self.send_header("content-type", "text/event-stream")
                chunk = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m",
                         "choices": [{"index": 0, "delta": text if isinstance(text, dict) else {"content": text}, "finish_reason": None}]}
                body = f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n"
            else:
                self.send_header("content-type", "application/json")
                body = json.dumps({"error": {"message": text, "code": status}})
            self.end_headers()
            self.wfile.write(body.encode())

    server = HTTPServer(("127.0.0.1", 0), Router)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    monkeypatch.setattr(agents, "RETRY_WAIT", 0)
    monkeypatch.setattr(agents, "ChatOpenAI", lambda **kw: ChatOpenAI(
        **{**kw, "base_url": f"http://127.0.0.1:{server.server_port}"}, http_client=httpx.Client(trust_env=False)))
    yield Router
    server.shutdown()


def test_moves_on_when_the_first_three_models_fail(router):
    router.replies = [(404, "Provider returned error"), (200, "answer")]
    assert agents._call([HumanMessage("hi")]).text == "answer"
    sent = [[r["model"], *r["models"]] for r in router.seen]
    assert sent[0] + sent[1] == agents.model_names()


def test_empty_answer_is_retried(router):
    router.replies = [(200, ""), (429, "busy"), (200, "answer")]
    assert agents._call([HumanMessage("hi")]).text == "answer"


def test_gives_up_after_two_rounds(router):
    router.replies = [(429, "busy")] * 4
    with pytest.raises(openai.RateLimitError):
        agents._call([HumanMessage("hi")]).text


@pytest.mark.parametrize("status,text", [(401, "bad key"), (429, "Rate limit exceeded: free-models-per-day")])
def test_does_not_retry_what_cannot_succeed(router, status, text):
    router.replies = [(status, text)]
    with pytest.raises(openai.APIError):
        agents._call([HumanMessage("hi")]).text


def test_model_can_be_set_in_env(router, monkeypatch):
    monkeypatch.setenv("OPENROUTER_MODEL", "my/model")
    router.replies = [(200, "answer")]
    agents._call([HumanMessage("hi")]).text
    assert router.seen[-1]["model"] == "my/model" and "models" not in router.seen[-1]


@pytest.mark.parametrize("answer", ["Person.", '{"kind": "place"}', ""])
def test_bad_plan_falls_back(monkeypatch, answer):
    monkeypatch.setattr(agents, "run_agent", lambda *args: answer)
    assert agents.research("x", [], 1) == agents.Plan()


def test_agent_uses_a_tool_and_sees_its_result(router):
    @tool
    def lookup(word: str) -> str:
        """Look up a word."""
        return f"meaning of {word}"

    def request(name):
        return {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                                "function": {"name": name, "arguments": '{"word": "forge"}'}}]}

    router.seen.clear()
    router.replies = [(200, request("lookup")), (200, request("unknown")), (200, "done")]
    assert agents.run_agent("goal", [lookup], 5) == "done"
    assert router.seen[0]["tools"][0]["function"]["name"] == "lookup"
    results = [m["content"] for m in router.seen[2]["messages"] if m["role"] == "tool"]
    assert results == ["meaning of forge", "The tool failed: KeyError"]


def test_agent_stops_at_its_turn_limit(router):
    call = {"tool_calls": [{"index": 0, "id": "c", "type": "function", "function": {"name": "x", "arguments": "{}"}}]}
    router.replies = [(200, call)] * 3
    assert agents.run_agent("goal", [], 3) == "" and not router.replies
