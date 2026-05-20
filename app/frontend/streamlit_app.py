"""Streamlit frontend for the Self-Debugging AI Data Analyst.

Manages UI layout, session state, file uploads, query input, and result
display including auto-visualization and debug traces.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from typing import Any, Optional

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit.runtime.scriptrunner import add_script_run_ctx

from app.backend.controller import Controller, PipelineResult
from app.backend.debugger import DebugOutcome
from app.backend.history import QueryHistory
from utils.config import settings

# ---------------------------------------------------------------------------
# Page configuration
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="AI Data Analyst",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Custom CSS
# ---------------------------------------------------------------------------

st.markdown(
    """
    <style>
    .stApp { background-color: #0e1117; }
    .block-container { padding-top: 2rem; }
    div[data-testid="stSidebar"] { background-color: #161b22; }
    .sql-block {
        background: #1e2430;
        border-left: 4px solid #58a6ff;
        padding: 12px 16px;
        border-radius: 6px;
        font-family: 'Fira Code', monospace;
        font-size: 14px;
        color: #c9d1d9;
        margin: 8px 0;
    }
    .insight-box {
        background: #0d2818;
        border-left: 4px solid #3fb950;
        padding: 12px 16px;
        border-radius: 6px;
        font-size: 15px;
        color: #c9d1d9;
        margin: 8px 0;
    }
    .error-box {
        background: #2d0f0f;
        border-left: 4px solid #f85149;
        padding: 12px 16px;
        border-radius: 6px;
        font-size: 15px;
        color: #f85149;
        margin: 8px 0;
    }
    .success-box {
        background: #0d2818;
        border-left: 4px solid #3fb950;
        padding: 12px 16px;
        border-radius: 6px;
        font-size: 15px;
        color: #3fb950;
        margin: 8px 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# Session state initialization
# ---------------------------------------------------------------------------

def _init_session_state() -> None:
    """Ensure all required session state keys exist."""
    defaults: dict[str, Any] = {
        "controller": None,
        "schema": None,
        "data_loaded": False,
        "file_info": None,
        "last_result": None,
        "history": QueryHistory(),
    }
    for key, default in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = default


_init_session_state()

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.header("📁 Data Source")

    # --- API Key Status ---
    api_key = settings.GROQ_API_KEY
    masked_key = f"••••{api_key[-6:]}" if len(api_key) > 6 else "••••••"
    is_valid_key = api_key != "gsk_placeholder" and api_key.startswith("gsk_")

    if is_valid_key:
        st.success(f"API Key: {masked_key}")
    else:
        st.error(
            "API Key not configured. "
            "Please set GROQ_API_KEY in your .env file."
        )

    st.divider()

    # --- File Upload ---
    uploaded_file = st.file_uploader(
        "Upload CSV or Excel",
        type=["csv", "xlsx", "xls"],
        help=f"Maximum file size: {settings.MAX_UPLOAD_MB} MB",
    )

    if uploaded_file is not None:
        # Check file size
        file_size_mb = uploaded_file.size / (1024 * 1024)
        if file_size_mb > settings.MAX_UPLOAD_MB:
            st.error(
                f"File too large ({file_size_mb:.1f} MB). "
                f"Maximum allowed: {settings.MAX_UPLOAD_MB} MB."
            )
        elif not st.session_state.data_loaded or st.session_state.get("uploaded_name") != uploaded_file.name:
            # Process the new file
            with st.spinner("Loading data..."):
                suffix = uploaded_file.name.split(".")[-1].lower()
                with tempfile.NamedTemporaryFile(suffix=f".{suffix}", delete=False) as tmp:
                    tmp.write(uploaded_file.read())
                    tmp_path = tmp.name

                try:
                    controller = Controller()
                    info = controller.load_file(tmp_path)
                    st.session_state.controller = controller
                    st.session_state.schema = info["schema"]
                    st.session_state.data_loaded = True
                    st.session_state.file_info = info
                    st.session_state.uploaded_name = uploaded_file.name
                    st.session_state.history = QueryHistory()

                    st.success(
                        f"Loaded **{uploaded_file.name}** — "
                        f"{info['row_count']:,} rows, {len(info['columns'])} columns."
                    )
                except Exception as exc:
                    st.error(f"Failed to load file: {exc}")
                    st.session_state.data_loaded = False

    st.divider()

    # --- Schema Tree View ---
    if st.session_state.data_loaded and st.session_state.schema:
        st.subheader("📋 Schema")
        for table_name, columns in st.session_state.schema.items():
            with st.expander(f"Table: `{table_name}`", expanded=True):
                for col_name, dtype in columns.items():
                    st.markdown(f"• `{col_name}` — **{dtype}**")

    st.divider()

    # --- Session Stats ---
    if st.session_state.history.total_queries > 0:
        st.subheader("📈 Session Stats")
        h = st.session_state.history
        st.metric("Total Queries", h.total_queries)
        col1, col2 = st.columns(2)
        col1.metric("✅ Success", h.success_queries)
        col2.metric("❌ Failed", h.failed_queries)

# ---------------------------------------------------------------------------
# Main Area
# ---------------------------------------------------------------------------

st.title("🤖 AI Data Analyst")
st.caption(
    "Upload a CSV or Excel file, then ask questions in plain English. "
    "The system will generate SQL, execute it safely, and provide insights."
)

if not st.session_state.data_loaded:
    st.info("👈 Upload a file using the sidebar to get started.")
    st.stop()

# --- Query Input ---
query_text = st.text_area(
    "Ask a question about your data:",
    placeholder="e.g., What is the average revenue by region?",
    height=100,
    key="query_input",
)

run_button = st.button(
    "▶️ Run Analysis",
    type="primary",
    disabled=not is_valid_key,
    use_container_width=True,
)

if not is_valid_key:
    st.warning("Configure a valid GROQ_API_KEY in .env to run queries.")

# --- Execute Pipeline ---
if run_button and query_text.strip():
    question = query_text.strip()
    controller: Controller = st.session_state.controller

    with st.status("Analyzing query...", expanded=True) as status:
        # Phase 1: Generating SQL
        status.update(label="🔄 Generating SQL...", state="running", expanded=True)

        result: PipelineResult = controller.process_query(question)

        if result.success:
            # Phase 2: Executing
            status.update(label="✅ Query executed successfully!", state="complete", expanded=False)
        else:
            status.update(label="❌ Analysis failed", state="error", expanded=True)

    st.session_state.last_result = result

    # --- Render Results ---
    if result.success:
        # Explanation
        if result.explanation:
            st.markdown(f"**Query Explanation:** {result.explanation}")

        # Generated SQL
        st.markdown("#### Generated SQL")
        st.markdown(f'<div class="sql-block">{result.sql}</div>', unsafe_allow_html=True)

        # Data Table
        st.markdown("#### Results")
        st.dataframe(
            result.df,
            use_container_width=True,
            height=400,
        )

        if result.truncated:
            st.warning(
                f"⏳ Results truncated to {settings.MAX_RESULT_ROWS:,} rows. "
                "Use a more specific query to narrow results."
            )

        # Download button
        csv_buffer = io.StringIO()
        result.df.to_csv(csv_buffer, index=False)
        csv_data = csv_buffer.getvalue().encode("utf-8")
        st.download_button(
            label="📥 Download CSV",
            data=csv_data,
            file_name="query_result.csv",
            mime="text/csv",
        )

        # Visualization
        if result.chart_figure is not None:
            st.markdown("#### Visualization")
            chart_type_label = result.chart_type.replace("_", " ").title()
            st.caption(f"Auto-detected chart type: **{chart_type_label}**")
            st.plotly_chart(result.chart_figure, use_container_width=True)

        # Insights
        if result.insight:
            st.markdown("#### Insights")
            st.markdown(f'<div class="insight-box">{result.insight}</div>', unsafe_allow_html=True)

        # Success banner
        st.markdown(
            f'<div class="success-box">'
            f"Query completed in {result.duration_ms:.0f} ms "
            f"({len(result.debug_result.attempts)} attempt(s))."
            f"</div>",
            unsafe_allow_html=True,
        )

    else:
        # Error display
        st.markdown(
            f'<div class="error-box">❌ {result.error_message}</div>',
            unsafe_allow_html=True,
        )

    # --- Debug Trace ---
    if result.debug_result and result.debug_result.attempts:
        with st.expander("🔧 Debug Trace & Retry Log", expanded=False):
            for attempt in result.debug_result.attempts:
                attempt_icon = "✅" if attempt.status == "executed" else "❌"
                st.markdown(f"**Attempt {attempt.attempt_number}** {attempt_icon}")
                st.caption(f"Time: {attempt.timestamp}")
                if attempt.sql:
                    st.code(attempt.sql, language="sql")
                if attempt.error_type:
                    st.error(f"**{attempt.error_type}:** {attempt.error_message}")
                if attempt.status == "executed":
                    st.success(f"Returned {attempt.result_rows} rows")
                st.divider()

# --- Query History ---
if st.session_state.history.total_queries > 0:
    with st.expander("📜 Query History", expanded=False):
        history_df = pd.DataFrame(st.session_state.history.to_display_list())
        if not history_df.empty:
            st.dataframe(history_df, use_container_width=True, height=300)
        if st.button("🗑️ Clear History"):
            st.session_state.history.clear()
            st.rerun()
