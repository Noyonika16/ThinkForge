"""Runs reports in the background, reuses recent ones, and limits each visitor."""
import hashlib
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock

import openai
from cachetools import TTLCache

from pdf_export import create_pdf
from pipeline import PipelineError, run_research_pipeline

log = logging.getLogger(__name__)

REPORTS_PER_DAY = int(os.getenv("REPORTS_PER_DAY") or 5)

_jobs = TTLCache(maxsize=200, ttl=6 * 3600)
_used = TTLCache(maxsize=10_000, ttl=24 * 3600)
_lock = Lock()
_pool = ThreadPoolExecutor(max_workers=3)


@dataclass
class Job:
    topic: str
    deep: bool
    user: str | None
    states: dict = field(default_factory=dict)
    text: str = ""
    actions: list = field(default_factory=list)
    result: dict | None = None
    error: str | None = None
    created: datetime = field(default_factory=lambda: datetime.now().astimezone())

    @property
    def running(self) -> bool:
        return self.result is None and self.error is None


def explain(exc: Exception) -> str:
    if isinstance(exc, PipelineError):
        return str(exc)
    if isinstance(exc, openai.AuthenticationError):
        return "OpenRouter rejected the API key. Check OPENROUTER_API_KEY in your .env file."
    if isinstance(exc, openai.RateLimitError) and "per-day" in str(exc):
        return "Today's free AI requests are used up. Try again tomorrow, or set a paid OPENROUTER_MODEL."
    if isinstance(exc, openai.APIError):
        return "All the free AI models are busy right now. Try again in a few minutes, or set a paid OPENROUTER_MODEL."
    return "The run failed. Please try again."


def _run(job: Job):
    try:
        result = run_research_pipeline(
            job.topic, job.deep, job.states.__setitem__, lambda text: setattr(job, "text", text),
            job.actions.append,
        )
        try:
            result["pdf"] = create_pdf(result["report"])
        except Exception:
            log.exception("PDF export failed")
            result["pdf"] = None
        job.result = result
    except Exception as exc:
        log.exception("pipeline failed")
        job.states.update({step: "error" for step, state in job.states.items() if state == "running"})
        with _lock:
            if job.user in _used:
                _used[job.user] -= 1
        job.error = explain(exc)


def get(job_id: str | None) -> Job | None:
    with _lock:
        return _jobs.get(job_id)


def start(topic: str, deep: bool, user: str | None = None, fresh: bool = False) -> str:
    """Start a report, or return the one already made for this question. user=None has no limit."""
    key = f"{' '.join(topic.lower().split())}|{deep}"
    job_id = hashlib.sha256(key.encode()).hexdigest()[:16]
    with _lock:
        job = _jobs.get(job_id)
        if job and (job.running or (job.result and not fresh)):
            return job_id
        if user:
            if _used.get(user, 0) >= REPORTS_PER_DAY:
                raise PipelineError(f"You have reached the limit of {REPORTS_PER_DAY} reports a day.")
            _used[user] = _used.get(user, 0) + 1
        _jobs[job_id] = job = Job(topic, deep, user)
    _pool.submit(_run, job)
    return job_id
