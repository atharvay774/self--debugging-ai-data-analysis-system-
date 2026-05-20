"""In-memory session query history.

Stores a timeline of all queries executed during the current session,
including timestamps, questions, generated SQL, outcomes, and result
metadata.  This is *not* persisted to disk — it lives only in session state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional


@dataclass
class QueryRecord:
    """A single historical query entry."""

    timestamp: str
    question: str
    sql: Optional[str] = None
    outcome: str = "unknown"  # success, error, safety_violation
    row_count: int = 0
    truncated: bool = False
    error_message: Optional[str] = None
    attempt_count: int = 1
    duration_ms: float = 0.0


class QueryHistory:
    """Thread-safe in-memory history of all queries in a session.

    Attributes:
        records: Chronological list of ``QueryRecord`` entries.
    """

    def __init__(self) -> None:
        self.records: list[QueryRecord] = []

    def add(
        self,
        question: str,
        sql: Optional[str] = None,
        outcome: str = "unknown",
        row_count: int = 0,
        truncated: bool = False,
        error_message: Optional[str] = None,
        attempt_count: int = 1,
        duration_ms: float = 0.0,
    ) -> QueryRecord:
        """Append a new query record to the history.

        Args:
            question: The user's natural language question.
            sql: The generated (or attempted) SQL string.
            outcome: The final outcome tag.
            row_count: Number of rows in the result.
            truncated: Whether the result was truncated.
            error_message: Error description if the query failed.
            attempt_count: Number of retry attempts.
            duration_ms: Total pipeline duration in milliseconds.

        Returns:
            The newly created ``QueryRecord``.
        """
        record = QueryRecord(
            timestamp=datetime.now(timezone.utc).isoformat(),
            question=question,
            sql=sql,
            outcome=outcome,
            row_count=row_count,
            truncated=truncated,
            error_message=error_message,
            attempt_count=attempt_count,
            duration_ms=duration_ms,
        )
        self.records.append(record)
        return record

    def get_recent(self, n: int = 10) -> list[QueryRecord]:
        """Return the *n* most recent query records.

        Args:
            n: Maximum number of records to return.

        Returns:
            A list of the most recent ``QueryRecord`` entries.
        """
        return self.records[-n:]

    def clear(self) -> None:
        """Clear all history records."""
        self.records.clear()

    @property
    def total_queries(self) -> int:
        """Return the total number of queries in history."""
        return len(self.records)

    @property
    def successful_queries(self) -> int:
        """Return the count of successful queries."""
        return sum(1 for r in self.records if r.outcome == "success")

    @property
    def failed_queries(self) -> int:
        """Return the count of failed queries."""
        return sum(1 for r in self.records if r.outcome != "success")

    def to_display_list(self) -> list[dict[str, Any]]:
        """Convert records to a list of dicts suitable for Streamlit display.

        Returns:
            A list of dictionaries with display-friendly fields.
        """
        return [
            {
                "#": idx + 1,
                "Time": r.timestamp.split("T")[1][:8],
                "Question": r.question[:80] + ("..." if len(r.question) > 80 else ""),
                "SQL": r.sql[:60] + ("..." if r.sql and len(r.sql) > 60 else "—"),
                "Outcome": r.outcome,
                "Rows": r.row_count,
                "Attempts": r.attempt_count,
            }
            for idx, r in enumerate(self.records)
        ]
