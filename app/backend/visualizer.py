"""Visualization engine — deterministic, rule-based auto-charting.

Analyses the output DataFrame's dtypes and column structure to select
the appropriate Plotly chart type.  This is NOT LLM-based — it uses
pure heuristic rules defined in the specification.
"""

from __future__ import annotations

from typing import Any, Optional, Tuple

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from utils.logger import get_logger

logger = get_logger(__name__)


class ChartType:
    """Enumeration of supported chart types."""
    LINE = "line"
    BAR = "bar"
    SCATTER = "scatter"
    HISTOGRAM = "histogram"
    NONE = "none"


def determine_chart_type(df: pd.DataFrame) -> str:
    """Determine the appropriate chart type based on DataFrame structure.

    Rules (applied in order):
        1. Index is Datetime AND Y-axis is Numeric → Line Chart.
        2. X-axis (first Object/String col) AND Y-axis (first Numeric col) → Bar Chart.
        3. X and Y are both Numeric → Scatter Plot.
        4. Only ONE Numeric column exists → Histogram.
        5. Otherwise → No chart.

    Args:
        df: The result DataFrame to analyse.

    Returns:
        A string identifier for the chart type.
    """
    if df.empty or len(df) < 2:
        return ChartType.NONE

    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    object_cols = df.select_dtypes(include=["object", "string", "category"]).columns.tolist()

    # Rule 1: Datetime index + numeric column → Line
    if isinstance(df.index, pd.DatetimeIndex) and numeric_cols:
        logger.info("Chart selection: Line (datetime index + numeric data).")
        return ChartType.LINE

    # Rule 2: Object X + Numeric Y → Bar
    if object_cols and numeric_cols and len(df.columns) >= 2:
        logger.info("Chart selection: Bar (object + numeric columns).")
        return ChartType.BAR

    # Rule 3: Two numeric columns → Scatter
    if len(numeric_cols) >= 2:
        logger.info("Chart selection: Scatter (two numeric columns).")
        return ChartType.SCATTER

    # Rule 4: Single numeric column → Histogram
    if len(numeric_cols) == 1:
        logger.info("Chart selection: Histogram (single numeric column).")
        return ChartType.HISTOGRAM

    logger.info("Chart selection: None (no suitable chart type).")
    return ChartType.NONE


def generate_chart(
    df: pd.DataFrame,
    chart_type: Optional[str] = None,
    title: str = "Query Result",
) -> Optional[go.Figure]:
    """Generate a Plotly figure based on the determined chart type.

    Args:
        df: The result DataFrame.
        chart_type: Override chart type, or ``None`` to auto-detect.
        title: Chart title.

    Returns:
        A Plotly ``Figure`` object, or ``None`` if no chart is appropriate.
    """
    if chart_type is None:
        chart_type = determine_chart_type(df)

    if chart_type == ChartType.NONE:
        return None

    try:
        numeric_cols = df.select_dtypes(include="number").columns.tolist()
        object_cols = df.select_dtypes(include=["object", "string", "category"]).columns.tolist()

        if chart_type == ChartType.LINE:
            if isinstance(df.index, pd.DatetimeIndex) and numeric_cols:
                fig = px.line(
                    df,
                    x=df.index,
                    y=numeric_cols[0],
                    title=title,
                    markers=True,
                )
                fig.update_layout(xaxis_title="Date")
                return fig

        elif chart_type == ChartType.BAR and object_cols and numeric_cols:
            fig = px.bar(
                df,
                x=object_cols[0],
                y=numeric_cols[0],
                title=title,
            )
            fig.update_layout(xaxis_title=object_cols[0], yaxis_title=numeric_cols[0])
            return fig

        elif chart_type == ChartType.SCATTER and len(numeric_cols) >= 2:
            fig = px.scatter(
                df,
                x=numeric_cols[0],
                y=numeric_cols[1],
                title=title,
            )
            fig.update_layout(
                xaxis_title=numeric_cols[0],
                yaxis_title=numeric_cols[1],
            )
            return fig

        elif chart_type == ChartType.HISTOGRAM and numeric_cols:
            fig = px.histogram(
                df,
                x=numeric_cols[0],
                title=title,
                nbins=min(30, max(5, len(df) // 5)),
            )
            fig.update_layout(
                xaxis_title=numeric_cols[0],
                yaxis_title="Count",
            )
            return fig

    except Exception as exc:
        logger.warning("Chart generation failed: %s", exc)
        return None

    return None
