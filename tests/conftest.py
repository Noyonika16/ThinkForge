import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agents  # noqa: E402
import jobs  # noqa: E402
import tools  # noqa: E402

def use(tool, **args):
    return AIMessage("", tool_calls=[{"name": tool, "args": args, "id": "1"}])


SEARCH = use("search_web", query="topic words", recent=True)
PLAN = '{"kind": "research", "needs_recent": true}'
REPORT = "## Report\n\nThe first fact is true [S1]. The second fact is wrong [S2, S99]."
REVIEW = """```json
{"score": 7, "summary": "Good.", "fixes": [
 {"quote": "The second fact is wrong [S2, S99].", "replacement": "The second fact is right [S2].", "reason": "bad number"},
 {"quote": "This sentence is not there.", "replacement": "x", "reason": "unclear"}]}
```"""


@pytest.fixture
def fakes(monkeypatch):
    """Replace the search, page and AI services. Returns a record of the calls."""
    calls = {"queries": [], "ask": 0, "error": None, "prompts": [],
             "answers": [SEARCH, PLAN, REPORT, REVIEW]}

    def call(messages, tools=(), on_text=lambda text: None):
        if calls["error"]:
            raise calls["error"]
        answer = calls["answers"][calls["ask"] % len(calls["answers"])]
        calls["ask"] += 1
        calls["prompts"].append(list(messages))
        answer = AIMessage(answer) if isinstance(answer, str) else answer
        on_text(answer.text)
        return answer

    def search_web(query):
        calls["queries"].append(query)
        return [{"title": f"Page {i}", "url": f"https://e{i}.com", "snippet": f"snip{i}"} for i in range(10)]

    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    monkeypatch.setenv("TAVILY_API_KEY", "x")
    monkeypatch.setattr(agents, "_call", call)
    monkeypatch.setattr(tools, "search_web", search_web)
    monkeypatch.setattr(tools, "read_pages", lambda urls: {u: f"text of {u}" for u in urls[1:]})
    monkeypatch.setattr(tools, "find_papers", lambda q: [{"title": "Paper", "url": "https://p.org", "snippet": "abs"}])
    monkeypatch.setattr(jobs, "create_pdf", lambda text: b"%PDF")
    jobs._jobs.clear()
    jobs._used.clear()
    return calls
