import threading
import time
from pathlib import Path

import httpx
import openai
import pytest
from streamlit.testing.v1 import AppTest

import agents
import jobs
from pipeline import PipelineError

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def wait(job_id):
    for _ in range(200):
        if not jobs.get(job_id).running:
            return jobs.get(job_id)
        time.sleep(0.02)
    raise AssertionError("the job did not finish")


def report_id(at):
    value = at.query_params["report"]
    return value if isinstance(value, str) else value[0]


def button(at, text):
    return next(b for b in at.button if text in b.label)


def generate(at, topic="topic"):
    at.text_input[0].set_value(topic)
    button(at, "Generate").click().run()
    if "report" in at.query_params:
        wait(report_id(at))
        at.run()
    return at


@pytest.fixture
def app(fakes):
    return AppTest.from_file(APP, default_timeout=30).run()


def test_report_is_shown_and_survives_a_refresh(app, fakes):
    generate(app)
    assert not app.exception
    assert sum("DONE" in m.value for m in app.markdown) == 3
    assert "topic words" in app.text[0].value
    assert any("## Sources" in m.value for m in app.markdown)

    again = AppTest.from_file(APP, default_timeout=30)
    again.query_params["report"] = report_id(app)
    again.run()
    assert again.text_input[0].value == "topic"
    assert any("## Sources" in m.value for m in again.markdown)
    assert fakes["ask"] == 4


def test_inputs_are_locked_while_running(app, monkeypatch):
    release = threading.Event()
    real = agents._call
    monkeypatch.setattr(agents, "_call", lambda *a, **k: release.wait(5) and real(*a, **k))
    app.text_input[0].set_value("topic")
    button(app, "Generate").click().run()
    assert app.text_input[0].disabled and button(app, "Generate").disabled
    while not jobs.get(report_id(app)).states:
        time.sleep(0.01)
    app.run()
    assert any("RUNNING" in m.value for m in app.markdown)
    release.set()
    wait(report_id(app))


def test_error_then_retry(app, fakes):
    fakes["error"] = RuntimeError("boom")
    generate(app)
    assert app.error[0].value == "The run failed. Please try again."
    app.toggle[0].set_value(True).run()
    app.toggle[0].set_value(False).run()
    assert fakes["ask"] == 0
    fakes["error"] = None
    button(app, "Retry").click().run()
    wait(report_id(app))
    app.run()
    assert not app.error and fakes["ask"] == 4


def test_empty_topic_and_missing_key(app, monkeypatch):
    generate(app, "  ")
    assert "enter a research topic" in app.warning[0].value
    monkeypatch.setenv("TAVILY_API_KEY", "")
    app.run()
    assert "TAVILY_API_KEY" in app.error[0].value and button(app, "Generate").disabled


def test_example_fills_the_topic(app):
    app.pills[0].set_value("CRISPR gene editing").run()
    assert app.text_input[0].value == "CRISPR gene editing"


def test_same_question_is_reused_unless_fresh(fakes):
    first = jobs.start("My  Topic", False)
    wait(first)
    assert jobs.start("my topic", False) == first and fakes["ask"] == 4
    jobs.start("my topic", False, fresh=True)
    wait(first)
    assert fakes["ask"] == 8


def test_visitor_limit_counts_only_finished_reports(fakes, monkeypatch):
    monkeypatch.setattr(jobs, "REPORTS_PER_DAY", 1)
    fakes["error"] = RuntimeError("boom")
    wait(jobs.start("a", False, "1.2.3.4"))
    fakes["error"] = None
    wait(jobs.start("a", False, "1.2.3.4"))
    with pytest.raises(PipelineError, match="limit"):
        jobs.start("b", False, "1.2.3.4")
    wait(jobs.start("b", False, "5.6.7.8"))


@pytest.mark.parametrize("kind,code,message,text", [
    (openai.NotFoundError, 404, "x", "busy"),
    (openai.AuthenticationError, 401, "x", "OPENROUTER_API_KEY"),
    (openai.RateLimitError, 429, "free-models-per-day", "tomorrow"),
])
def test_ai_errors_say_what_to_do(kind, code, message, text):
    response = httpx.Response(code, request=httpx.Request("POST", "https://x"))
    assert text in jobs.explain(kind(message, response=response, body=None))
