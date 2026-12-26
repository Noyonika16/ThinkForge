import html
from pathlib import Path

import streamlit as st

import jobs
from pipeline import STEPS, PipelineError, missing_keys

STEP_INFO = {
    "research": ("Research Agent", "Chooses its own searches and reads the pages until it knows enough"),
    "writer": ("Writer", "Drafts the report with citations"),
    "checker": ("Fact-Check Agent", "Checks claims, looks for evidence and corrects mistakes"),
}
STATUS = {
    "waiting": ("WAITING", ""), "running": ("● RUNNING", "active"),
    "done": ("✓ DONE", "done"), "error": ("✕ FAILED", ""),
}
EXAMPLES = ["LLM agents", "CRISPR gene editing", "Fusion energy progress"]


def label(text: str, color: str):
    st.markdown(f'<div class="panel-label {color}">{text}</div>', unsafe_allow_html=True)


def start(topic: str, deep: bool, fresh: bool = False):
    if not topic.strip():
        st.session_state.notice = "Please enter a research topic first."
        return
    try:
        # The address is empty when the app runs on your own computer, so there is no limit there.
        st.query_params["report"] = jobs.start(topic.strip()[:300], deep, st.context.ip_address, fresh)
    except PipelineError as exc:
        st.session_state.notice = str(exc)


def use_example():
    st.session_state.topic = st.session_state.example or ""


st.set_page_config(page_title="ThinkForge · AI Research", page_icon="🔬", layout="wide")
st.html(f"<style>{Path(__file__).with_name('style.css').read_text(encoding='utf-8')}</style>")
st.markdown("""
<div class="hero">
    <div class="hero-eyebrow">Agentic AI Research</div>
    <h1>Think<span>Forge</span></h1>
    <p class="hero-sub">Turn raw questions into deep insights — with every source linked.</p>
</div>
<div class="divider"></div>
""", unsafe_allow_html=True)

job_id = st.query_params.get("report")
job = jobs.get(job_id)
running = bool(job and job.running)
keys = missing_keys()

if job and st.session_state.get("shown") != job_id:  # reopened from a link, or after a refresh
    st.session_state.update(shown=job_id, topic=job.topic, deep=job.deep)

col_input, _, col_pipeline = st.columns([5, 0.5, 4])

with col_input:
    st.text_input("Research Topic", placeholder="e.g. Quantum computing breakthroughs", key="topic",
                  max_chars=300, disabled=running)
    st.toggle("🔬 Deep Research Mode", help="Also reads academic papers", key="deep", disabled=running)
    st.button("⚡  Generate Detailed Report", width="stretch", disabled=running or bool(keys),
              on_click=lambda: start(st.session_state.topic, st.session_state.deep))
    st.pills("Try", EXAMPLES, key="example", on_change=use_example, disabled=running)
    if keys:
        st.error(f"Missing API key: {', '.join(keys)}. Add it to your .env file and restart.")
    if notice := st.session_state.pop("notice", None):
        st.warning(notice)


@st.fragment(run_every=1 if running else None)
def show_steps():
    for number, step in enumerate(STEPS, 1):
        title, description = STEP_INFO[step]
        state = job.states.get(step, "waiting") if job else "waiting"
        text, card = STATUS[state]
        st.markdown(f"""
        <div class="step-card {card}"><div class="step-header">
            <span class="step-num">0{number}</span><span class="step-title">{title}</span>
            <span class="step-status status-{state}">{text}</span></div>
            <div class="step-desc">{description}</div></div>
        """, unsafe_allow_html=True)
    if job and job.actions:
        st.caption("What the agents did")
        st.text("\n".join(f"{n}. {action}" for n, action in enumerate(job.actions, 1)))


@st.fragment(run_every=1)
def show_draft():
    if not job.running:
        st.rerun()
    st.info("You can close this page. Open the same link later to see the report.")
    st.markdown(job.text)


with col_pipeline:
    st.markdown('<div class="section-heading">Pipeline</div>', unsafe_allow_html=True)
    show_steps()

if running:
    show_draft()
elif job_id and not job:
    st.info("This report has expired. Generate it again to see it.")
elif job and job.error:
    st.error(job.error)
    st.button("↻ Retry", on_click=start, args=(job.topic, job.deep))
elif job:
    result = job.result
    st.markdown('<div class="divider"></div>', unsafe_allow_html=True)
    for warning in result["warnings"]:
        st.warning(warning)

    with st.container(border=True):
        label("📝 Final Research Report", "orange")
        st.markdown(result["report"])

    # on_click="ignore" stops a download from rerunning the page.
    with st.container(horizontal=True):
        if result["pdf"]:
            st.download_button("⬇ PDF", result["pdf"], "research_report.pdf", on_click="ignore")
        st.download_button("⬇ Markdown", result["report"], "research_report.md", on_click="ignore")
        st.button("↻ Fresh report", on_click=start, args=(job.topic, job.deep, True),
                  help=f"This one was made at {job.created:%H:%M} (server time)")
    if not result["pdf"]:
        st.warning("The PDF could not be made. Run `playwright install chromium`.")

    if review := result["review"]:
        with st.container(border=True):
            label(f"🧐 Fact Check · {review.score}/10", "green")
            st.markdown(review.summary)
            for note in result["notes"]:
                st.markdown(f"- {note}")

    with st.expander("🔍 What the AI read from each source"):
        for source in result["sources"]:
            st.markdown(
                f'<div class="result-panel"><div class="result-panel-title">{source["id"]} · '
                f'{html.escape(source["title"])}</div><div class="result-content">'
                f'{html.escape(source["text"])}</div></div>', unsafe_allow_html=True)
