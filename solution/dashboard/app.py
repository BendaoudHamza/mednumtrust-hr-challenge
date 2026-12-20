"""MNT-RH Assistant: monitoring dashboard (step 7).   streamlit run dashboard/app.py

Six pages (dashboard/pages.py) over the monitoring views only (dashboard/data.py, db/monitoring/010_views.sql).
Read-only: nothing here writes to the database or calls the assistant.
"""

import streamlit as st

from dashboard import data, pages

REFRESH = "15s"
# Carbon look (theme in dashboard/.streamlit/config.toml). Light CSS on our own keyed containers only (.st-key-*):
# the header bar, white KPI tiles and white chart cards on the gray g10 page, as Carbon tiles.
CARBON_CSS = """<style>
.st-key-carbon_header { background: #161616; padding: 0.75rem 1rem; }
.st-key-carbon_header p { color: #f4f4f4; margin: 0; font-size: 14px; letter-spacing: 0.16px; }
.st-key-carbon_header strong { font-weight: 600; }
[class*="st-key-kpi_"] { background: #ffffff; padding: 1rem; min-height: 7rem; }
[class*="st-key-card_"] { background: #ffffff; }
</style>"""

st.set_page_config(page_title="MNT-RH Assistant monitoring", page_icon=":material/monitoring:", layout="wide")

PAGES = [
    st.Page(
        pages.overview,
        title="Overview",
        icon=":material/dashboard:",
        url_path="overview",
        default=True,
        help="Requests, error rate, latency and guardrails mode for the chosen period.",
    ),
    st.Page(
        pages.pipeline,
        title="Pipeline",
        icon=":material/timer:",
        url_path="pipeline",
        help="Latency of each stage of the pipeline and model calls per question.",
    ),
    st.Page(
        pages.routes,
        title="Routes & understanding",
        icon=":material/alt_route:",
        url_path="routes",
        help="Route mix, clarifications and how the latest questions were understood.",
    ),
    st.Page(
        pages.security,
        title="Security",
        icon=":material/shield:",
        url_path="security",
        help="Refusals of the input guard, the SQL checks and row-level security, k-anonymity and output findings.",
    ),
    st.Page(
        pages.documents,
        title="RAG",
        icon=":material/description:",
        url_path="rag",
        help="Abstentions, corrective retries, cited sources, archived and not-in-force documents.",
    ),
    st.Page(
        pages.learning,
        title="Learning",
        icon=":material/school:",
        url_path="learning",
        help="Feedback accepted or rejected, learned terms and stored preferences.",
    ),
]
page = st.navigation(PAGES, position="top")
st.html(CARBON_CSS)
with st.container(key="carbon_header"):
    st.markdown("**MNT-RH Assistant** · Monitoring")

with st.sidebar:
    st.segmented_control("Period", list(data.PERIODS), default="24 h", required=True, key="period", bind="query-params")
    live = st.toggle(f"Auto-refresh every {REFRESH}", value=True, key="live")
    st.caption("Read-only. Login mnt_dashboard sees the monitoring views only: no answer, no SQL text, no id, no HR table.")

st.title(page.title, anchor=False)
st.caption(f"Period: {pages.period()}")


@st.fragment(run_every=REFRESH if live else None)
def body():
    page.run()


body()
