"""SQLite query executor with row truncation and error classification.

Wraps ``sqlite3`` to provide safe execution, automatic LIMIT enforcement,
and structured error handling that maps SQLite errors to the taxonomy.
"""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd
import sqlite3

from app.backend.exceptions import (
    RuntimeSQLError,
    SchemaMismatchError,
    SQLSyntaxError,
)
from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


class QueryExecutor:
    """Executes SQL against a live SQLite connection.

    Attributes:
        conn: Active SQLite connection.
        max_rows: Maximum rows to return (from settings).
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.max_rows: int = settings.MAX_RESULT_ROWS

    def execute(self, sql: str) -> pd.DataFrame:
        """Execute a SELECT query and return results as a DataFrame.

        If the result exceeds ``MAX_RESULT_ROWS``, the DataFrame is truncated
        and a warning flag is set.

        Args:
            sql: The SQL string to execute. Must be a SELECT.

        Returns:
            A tuple ``(DataFrame, truncated_flag)`` — the result set and a
            boolean indicating whether rows were truncated.

        Raises:
            SQLSyntaxError: If SQLite reports a syntax error.
            SchemaMismatchError: If a table or column is missing.
            RuntimeSQLError: For runtime errors (type mismatch, etc.).
        """
        sql_clean = sql.strip()
        if not sql_clean.upper().startswith("SELECT"):
            raise SQLSyntaxError("Only SELECT queries are allowed for execution.")

        try:
            # Inject LIMIT if not already present
            sql_limited = self._ensure_limit(sql_clean)

            logger.info("Executing SQL: %s", sql_limited[:200])
            df = pd.read_sql_query(sql_limited, self.conn)

            truncated = len(df) >= self.max_rows
            if truncated:
                df = df.head(self.max_rows)
                logger.warning(
                    "Result truncated to %d rows (returned %d+).",
                    self.max_rows,
                    len(df),
                )

            return df, truncated

        except sqlite3.OperationalError as exc:
            raise self._classify_operational_error(exc, sql_clean) from exc
        except sqlite3.ProgrammingError as exc:
            raise SQLSyntaxError(str(exc)) from exc
        except sqlite3.Error as exc:
            raise RuntimeSQLError(str(exc)) from exc

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_limit(self, sql: str) -> str:
        """Append a LIMIT clause if the SQL does not already have one."""
        upper = sql.upper().rstrip().rstrip(";")
        if upper.endswith("LIMIT") or "LIMIT " in upper:
            return sql
        return f"{sql.rstrip(';')} LIMIT {self.max_rows + 1};"

    @staticmethod
    def _classify_operational_error(
        exc: sqlite3.OperationalError,
        sql: str,
    ) -> SQLSyntaxError | SchemaMismatchError | RuntimeSQLError:
        """Classify an ``OperationalError`` into the appropriate taxonomy."""
        msg = str(exc).lower()

        if "no such column" in msg or "no such table" in msg:
            return SchemaMismatchError(str(exc))
        if "syntax error" in msg or "near" in msg:
            return SQLSyntaxError(str(exc))
        if "division by zero" in msg:
            return RuntimeSQLError(str(exc))
        if "datatype mismatch" in msg:
            return RuntimeSQLError(str(exc))

        # Default to syntax error for unknown operational errors
        return SQLSyntaxError(str(exc))
