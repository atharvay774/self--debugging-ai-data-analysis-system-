"""Main orchestrator — facade pattern coordinating the entire pipeline.

This module is the single entry-point for the Streamlit frontend.  It
orchestrates: file ingestion → schema extraction → SQL generation →
debug loop → insight generation → visualization.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd

from app.backend.debugger import DebugOutcome, Debugger, DebugResult
from app.backend.executor import QueryExecutor
from app.backend.history import QueryHistory
from app.backend.insight_generator import InsightGenerator
from app.backend.schema_processor import SchemaProcessor
from app.backend.sql_generator import SQLGenerator
from app.backend.validator import SQLValidator
from app.backend.visualizer import determine_chart_type, generate_chart
from groq import Groq
from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class PipelineResult:
    """Complete output from a single analysis pipeline run."""

    success: bool
    df: Optional[pd.DataFrame] = None
    sql: Optional[str] = None
    truncated: bool = False
    explanation: str = ""
    insight: str = ""
    chart_type: str = "none"
    chart_figure: Optional[Any] = None  # plotly.graph_objects.Figure
    debug_result: Optional[DebugResult] = None
    error_message: Optional[str] = None
    duration_ms: float = 0.0


class Controller:
    """Facade that coordinates all backend components.

    Typical lifecycle:
        1. ``load_file`` — ingest a CSV/Excel file.
        2. ``process_query`` — run the full pipeline for a question.
        3. ``get_history`` — retrieve session history.

    Attributes:
        schema_processor: Handles file → SQLite conversion.
        history: In-memory query history.
    """

    def __init__(self) -> None:
        self.schema_processor = SchemaProcessor()
        self.history = QueryHistory()
        self._conn: Optional[sqlite3.Connection] = None
        self._schema: Optional[dict[str, dict[str, str]]] = None
        self._table_name: Optional[str] = None

    # ------------------------------------------------------------------
    # File loading
    # ------------------------------------------------------------------

    def load_file(self, file_path: str) -> dict[str, Any]:
        """Load a CSV/Excel file into the in-memory SQLite database.

        Args:
            file_path: Path to the uploaded file.

        Returns:
            A dict with keys: ``table_name``, ``row_count``, ``schema``,
            ``columns``, and ``dtypes``.
        """
        self.schema_processor.load_file(file_path)
        self._conn = self.schema_processor.to_sqlite()
        self._schema = self.schema_processor.get_schema()
        self._table_name = self.schema_processor.table_name

        df = self.schema_processor.df
        return {
            "table_name": self._table_name,
            "row_count": len(df),
            "schema": self._schema,
            "columns": list(df.columns),
            "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
        }

    # ------------------------------------------------------------------
    # Query processing
    # ------------------------------------------------------------------

    def process_query(self, question: str) -> PipelineResult:
        """Run the full analysis pipeline for a single natural-language query.

        Steps:
            1. Generate SQL via Groq.
            2. Validate (AST + semantic).
            3. Execute against SQLite.
            4. Debug loop on failure.
            5. Generate insights.
            6. Auto-visualise.

        Args:
            question: The user's natural language question.

        Returns:
            A ``PipelineResult`` with all outputs populated.
        """
        start_time = time.perf_counter()

        if self._conn is None or self._schema is None:
            return PipelineResult(
                success=False,
                error_message="No data loaded. Please upload a file first.",
                duration_ms=0.0,
            )

        try:
            # Build pipeline components
            groq_client = Groq(api_key=settings.GROQ_API_KEY)
            sql_gen = SQLGenerator(client=groq_client)
            validator = SQLValidator(dialect="sqlite")
            executor = QueryExecutor(self._conn)
            debugger = Debugger(
                sql_generator=sql_gen,
                executor=executor,
                validator=validator,
            )

            # Get sample data for prompt context
            samples = self.schema_processor.get_sample_data(n_rows=3)

            # Run the debug loop
            debug_result = debugger.run(
                schema=self._schema,
                question=question,
                samples=samples,
            )

            elapsed_ms = (time.perf_counter() - start_time) * 1000

            if debug_result.outcome != DebugOutcome.SUCCESS:
                self._record_history(
                    question=question,
                    debug_result=debug_result,
                    elapsed_ms=elapsed_ms,
                )
                return PipelineResult(
                    success=False,
                    debug_result=debug_result,
                    error_message=debug_result.final_error,
                    duration_ms=elapsed_ms,
                )

            # --- Post-processing ---
            df = debug_result.df
            sql = debug_result.sql

            # Generate explanation
            explanation = self._generate_explanation(sql, question)

            # Generate insights
            insight_gen = InsightGenerator(client=groq_client)
            insight = insight_gen.generate(df, question)

            # Auto-visualise
            chart_type = determine_chart_type(df)
            chart_fig = generate_chart(df, chart_type=chart_type, title=question)

            self._record_history(
                question=question,
                debug_result=debug_result,
                elapsed_ms=elapsed_ms,
            )

            return PipelineResult(
                success=True,
                df=df,
                sql=sql,
                truncated=debug_result.truncated,
                explanation=explanation,
                insight=insight,
                chart_type=chart_type,
                chart_figure=chart_fig,
                debug_result=debug_result,
                duration_ms=elapsed_ms,
            )

        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start_time) * 1000
            logger.error("Pipeline failed: %s", exc, exc_info=True)
            return PipelineResult(
                success=False,
                error_message=f"Pipeline error: {exc}",
                duration_ms=elapsed_ms,
            )

    # ------------------------------------------------------------------
    # Accessors
    # ------------------------------------------------------------------

    def get_schema(self) -> Optional[dict[str, dict[str, str]]]:
        """Return the current database schema."""
        return self._schema

    def get_history(self) -> QueryHistory:
        """Return the session query history."""
        return self.history

    def get_connection(self) -> Optional[sqlite3.Connection]:
        """Return the active SQLite connection."""
        return self._conn

    def close(self) -> None:
        """Close the SQLite connection and clean up."""
        self.schema_processor.close()
        self._conn = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _record_history(
        self,
        question: str,
        debug_result: DebugResult,
        elapsed_ms: float,
    ) -> None:
        """Append a query record to the session history."""
        outcome = (
            "success"
            if debug_result.outcome == DebugOutcome.SUCCESS
            else debug_result.outcome.value
        )
        self.history.add(
            question=question,
            sql=debug_result.sql,
            outcome=outcome,
            row_count=len(debug_result.df) if debug_result.df else 0,
            truncated=debug_result.truncated,
            error_message=debug_result.final_error,
            attempt_count=len(debug_result.attempts),
            duration_ms=elapsed_ms,
        )

    @staticmethod
    def _generate_explanation(sql: str, question: str) -> str:
        """Generate a concise English explanation of what the SQL does.

        This is a lightweight template-based explanation, not LLM-generated,
        to keep latency low.

        Args:
            sql: The generated SQL string.
            question: The user's question.

        Returns:
            A 1-2 sentence explanation string.
        """
        import re

        # Detect key SQL operations
        upper_sql = sql.upper().strip()
        operations: list[str] = []

        if "GROUP BY" in upper_sql:
            operations.append("groups the data")
        if "ORDER BY" in upper_sql:
            operations.append("sorts the results")
        if "LIMIT" in upper_sql:
            limit_match = re.search(r"LIMIT\s+(\d+)", upper_sql)
            limit_val = limit_match.group(1) if limit_match else "a set number of"
            operations.append(f"limits output to {limit_val} rows")

        if "AVG(" in upper_sql:
            operations.append("calculates the average of")
        elif "COUNT(" in upper_sql:
            operations.append("counts")
        elif "SUM(" in upper_sql:
            operations.append("sums")
        elif "MIN(" in upper_sql:
            operations.append("finds the minimum of")
        elif "MAX(" in upper_sql:
            operations.append("finds the maximum of")

        if "WHERE" in upper_sql:
            operations.append("filters")

        if "JOIN" in upper_sql:
            operations.append("joins tables")

        if operations:
            ops_str = ", then ".join(operations)
            explanation = (
                f"This query {ops_str} to answer: '{question[:80]}'."
            )
        else:
            explanation = (
                f"This query retrieves data from the table to answer: "
                f"'{question[:80]}'."
            )

        return explanation
