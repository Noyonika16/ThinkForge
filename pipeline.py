"""The research pipeline, used by both the app and the command line."""
import argparse
import logging
import os
import re
from datetime import date

from langchain_core.tools import tool

import agents
import tools

log = logging.getLogger(__name__)

STEPS = ("research", "writer", "checker")
RESEARCH_SEARCHES = 4
CHECKER_SEARCHES = 2
REQUIRED_KEYS = ("OPENROUTER_API_KEY", "TAVILY_API_KEY")


class PipelineError(Exception):
    """A failure whose message can be shown to the user."""


def _ignore(*_args):
    pass


def missing_keys() -> list[str]:
    return [key for key in REQUIRED_KEYS if not os.getenv(key)]


def format_sources(sources: list[dict], limit: int | None = None) -> str:
    def clean(text):  # a page must not be able to close its own tag
        return re.sub(r"</?source", "", text, flags=re.I)

    return "\n\n".join(
        f'<source id="{s["id"]}">\n{clean(s["title"])}\n{clean(s["text"][:limit])}\n</source>' for s in sources
    )


class Library:
    """The numbered sources of one report, and the search tools that add to them."""

    def __init__(self, topic: str, on_action=_ignore):
        self.topic, self.on_action = topic, on_action
        self.sources = []

    def _add(self, found: list[dict], query: str, limit: int | None) -> str:
        known = {s["url"] for s in self.sources}
        new = list({item["url"]: item for item in found if item["url"] not in known}.values())
        pages = tools.read_pages([item["url"] for item in new])
        for item in new:
            text = tools.best_chunks(f"{item['snippet']} {pages.get(item['url'], '')}", f"{self.topic} {query}")
            self.sources.append({"id": f"S{len(self.sources) + 1}", **item, "text": text})
        return format_sources(self.sources[len(self.sources) - len(new):], limit) if new else "Nothing new was found."

    def web(self, query: str, recent: bool, limit: int | None = None) -> str:
        self.on_action(f"Searched the web for “{query}”")
        year = date.today().year
        return self._add(tools.search_web(f"{query} {year - 1} {year}" if recent else query), query, limit)

    def papers(self, query: str, limit: int | None = None) -> str:
        self.on_action(f"Searched academic papers for “{query}”")
        return self._add(tools.find_papers(query), query, limit)

    def tools(self, searches: int, papers: bool, limit: int | None = None) -> list:
        """Search tools that share a limit. An agent can search, but not open an address of its choice."""
        left = searches

        def spend(search, *args):
            nonlocal left
            if left == 0:
                return "No searches left. Finish with what you have."
            left -= 1
            return search(*args, limit)

        @tool
        def search_web(query: str, recent: bool) -> str:
            """Search the web and read the best pages. Set recent to true to favour the last two years."""
            return spend(self.web, query, recent)

        @tool
        def search_papers(query: str) -> str:
            """Search academic papers and read their abstracts and open copies."""
            return spend(self.papers, query)

        return [search_web, search_papers] if papers else [search_web]


def apply_fixes(report: str, fixes: list) -> tuple[str, list[str]]:
    """Make the checker's corrections. A quote that is not in the report exactly once is only noted."""
    notes = []
    for fix in fixes:
        done = len(fix.quote) > 15 and report.count(fix.quote) == 1
        if done:
            report = report.replace(fix.quote, fix.replacement)
        notes.append(f"{'Corrected' if done else 'Please check'}: “{fix.quote}” ({fix.reason})")
    return report, notes


def add_source_list(report: str, sources: list[dict]) -> str:
    """Drop citations to sources that do not exist, then list the cited ones."""
    known = {s["id"] for s in sources}
    cited = set()

    def fix(match):
        ids = [i for i in re.findall(r"S\d+", match.group()) if i in known]
        cited.update(ids)
        return "".join(f"[{i}]" for i in ids)

    report = re.sub(r"\[S\d+(?:\s*[,;]\s*S\d+)*\]", fix, report).replace("![", "[")
    lines = []
    for s in [s for s in sources if s["id"] in cited] or sources:
        title = re.sub(r"([\[\]\\])", r"\\\1", " ".join(s["title"].split()))
        lines.append(f"- [{s['id']}] [{title}](<{s['url']}>)")
    heading = "Sources" if cited else "Sources consulted"
    return f"{report.rstrip()}\n\n## {heading}\n\n" + "\n".join(lines)


def run_research_pipeline(
    topic: str, deep_research: bool = False, on_step=_ignore, on_text=_ignore, on_action=_ignore
) -> dict:
    """Run every step. Callbacks get (step, state), the draft so far, and each search an agent makes."""
    if missing_keys():
        raise PipelineError(f"Missing API key: {', '.join(missing_keys())}. Add it to your .env file.")
    library, warnings = Library(topic, on_action), []

    on_step("research", "running")
    plan = agents.research(
        topic, library.tools(RESEARCH_SEARCHES, deep_research, limit=600), RESEARCH_SEARCHES + 2
    )
    if not library.sources:  # the agent did not search, or its searches failed
        library.web(topic, plan.needs_recent)
    if not library.sources:
        raise PipelineError("The search found nothing for this topic. Try different words.")
    on_step("research", "done")

    on_step("writer", "running")
    context = format_sources(library.sources)
    report = agents.write_report(topic, plan, context, on_text)
    on_step("writer", "done")

    on_step("checker", "running")
    review, notes = None, []
    try:
        review = agents.review_report(
            report, context, library.tools(CHECKER_SEARCHES, deep_research), CHECKER_SEARCHES + 2
        )
        report, notes = apply_fixes(report, review.fixes)
    except Exception:
        log.warning("fact check failed", exc_info=True)
        warnings.append("The fact check could not be completed, so check important claims yourself.")
    on_step("checker", "done")

    return {
        "sources": library.sources, "report": add_source_list(report, library.sources),
        "review": review, "notes": notes, "warnings": warnings,
    }


def main():
    parser = argparse.ArgumentParser(description="Write a research report.")
    parser.add_argument("topic")
    parser.add_argument("--deep", action="store_true", help="also search academic papers")
    args = parser.parse_args()
    try:
        result = run_research_pipeline(
            args.topic, args.deep, lambda step, state: print(f"[{step}] {state}", flush=True),
            on_action=lambda action: print(f"  {action}", flush=True),
        )
    except PipelineError as exc:
        raise SystemExit(f"Error: {exc}")
    print("\n" + result["report"])
    if result["review"]:
        print(f"\n--- Fact check: {result['review'].score}/10 ---\n{result['review'].summary}")
    for line in result["notes"] + result["warnings"]:
        print(f"- {line}")


if __name__ == "__main__":
    main()
