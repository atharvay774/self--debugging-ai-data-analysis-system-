"""Tests for the self-debugging retry loop and error taxonomy.

Validates that:
  - Successful queries pass through without retries.
  - SchemaMismatchError triggers correction and retries.
  - SafetyViolationError halts immediately (zero retries).
  - LLMParseError allows max 1 retry.
  - RuntimeSQLError allows max 1 retry then halts.
  - The loop stops when MAX_RETRIES is reached.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from app.backend.debugger import DebugOutcome, Debugger
from app.backend.exceptions import (
    LLMParseError,
    RuntimeSQLError,
    SafetyViolationError,
    SchemaMismatchError,
    SemanticValidationError,
)
from app.backend.executor import QueryExecutor
from app.backend.sql_generator import SQLGenerator
from app.backend.validator import SQLValidator


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_generator(
    responses: list[str],
    correction_responses: list[str] | None = None,
    semantic_responses: list[str] | None = None,
) -> MagicMock:
    """Create a mock SQLGenerator with configurable responses.

    Args:
        responses: List of SQL strings for ``generate_sql`` calls.
        correction_responses: List of SQL strings for ``correct_sql`` calls.
        semantic_responses: List of SQL strings for ``correct_semantic`` calls.

    Returns:
        A MagicMock of SQLGenerator.
    """
    mock_gen = MagicMock(spec=SQLGenerator)
    mock_gen.generate_sql.side_effect = responses[:]

    if correction_responses is not None:
        mock_gen.correct_sql.side_effect = correction_responses[:]
    if semantic_responses is not None:
        mock_gen.correct_semantic.side_effect = semantic_responses[:]

    return mock_gen


def _make_mock_executor(responses: list[tuple[pd.DataFrame, bool]]) -> MagicMock:
    """Create a mock QueryExecutor with configurable responses.

    Args:
        responses: List of (DataFrame, truncated) tuples for ``execute`` calls.

    Returns:
        A MagicMock of QueryExecutor.
    """
    mock_exec = MagicMock(spec=QueryExecutor)
    mock_exec.execute.side_effect = responses[:]
    return mock_exec


def _success_df() -> pd.DataFrame:
    """Return a simple successful result DataFrame."""
    return pd.DataFrame({"department": ["Engineering", "Sales"], "avg_salary": [75000, 66500]})


# ---------------------------------------------------------------------------
# Tests: Success path
# ---------------------------------------------------------------------------

class TestDebuggerSuccess:
    """Debugger should succeed on the first valid attempt."""

    @patch("utils.config.settings")
    def test_success_first_attempt(self, mock_settings: MagicMock) -> None:
        """A valid SQL that executes on the first try should succeed."""
        mock_settings.MAX_RETRIES = 3

        gen = _make_mock_generator(["SELECT * FROM employees LIMIT 100;"])
        df = _success_df()
        exec_mock = _make_mock_executor([(df, False)])
        validator = SQLValidator(dialect="sqlite")

        debugger = Debugger(sql_generator=gen, executor=exec_mock, validator=validator)
        result = debugger.run(
            schema={"employees": {"id": "INTEGER", "name": "TEXT"}},
            question="Show all employees",
        )

        assert result.outcome == DebugOutcome.SUCCESS
        assert result.sql == "SELECT * FROM employees LIMIT 100;"
        assert len(result.attempts) == 1
        assert result.df is not None


# ---------------------------------------------------------------------------
# Tests: SafetyViolation — zero retries
# ---------------------------------------------------------------------------

class TestDebuggerSafetyViolation:
    """SafetyViolationError must halt immediately with zero retries."""

    @patch("utils.config.settings")
    def test_safety_violation_halt_immediately(self, mock_settings: MagicMock) -> None:
        """When validator raises SafetyViolationError, the loop must stop."""
        mock_settings.MAX_RETRIES = 3

        gen = _make_mock_generator(["ATTACH DATABASE 'evil' AS evil;"])
        # Executor should never be called
        exec_mock = _make_mock_executor([])
        validator = SQLValidator(dialect="sqlite")

        debugger = Debugger(sql_generator=gen, executor=exec_mock, validator=validator)
        result = debugger.run(
            schema={"employees": {"id": "INTEGER"}},
            question="malicious query",
        )

        assert result.outcome == DebugOutcome.SAFETY_VIOLATION
        assert len(result.attempts) == 1
        assert result.attempts[0].error_type == "SafetyViolationError"
        # Executor must NOT have been called
        exec_mock.execute.assert_not_called()


# ---------------------------------------------------------------------------
# Tests: SchemaMismatch — retry with correction
# ---------------------------------------------------------------------------

class TestDebuggerSchemaMismatch:
    """SchemaMismatchError should trigger correction and retry."""

    @patch("utils.config.settings")
    def test_retry_then_success(self, mock_settings: MagicMock) -> None:
        """Two schema mismatches followed by a success should work."""
        mock_settings.MAX_RETRIES = 3

        # Generate returns bad SQL twice, correct_sql returns fixed SQL twice
        gen = MagicMock(spec=SQLGenerator)
        gen.generate_sql.side_effect = [
            "SELECT * FROM nonexistent;",      # attempt 1 - bad
            "SELECT * FROM nonexistent;",      # attempt 2 - bad
            "SELECT * FROM employees;",        # attempt 3 - good
        ]
        gen.correct_sql.side_effect = [
            "SELECT * FROM employees;",        # correction for attempt 1
            "SELECT * FROM employees;",        # correction for attempt 2
        ]

        df = _success_df()
        exec_mock = MagicMock(spec=QueryExecutor)
        exec_mock.execute.side_effect = [
            SchemaMismatchError("no such table: nonexistent"),  # attempt 1
            SchemaMismatchError("no such table: nonexistent"),  # attempt 2
            (df, False),                                         # attempt 3
        ]

        validator = SQLValidator(dialect="sqlite")
        debugger = Debugger(sql_generator=gen, executor=exec_mock, validator=validator)
        result = debugger.run(
            schema={"employees": {"id": "INTEGER", "name": "TEXT"}},
            question="Show all employees",
        )

        assert result.outcome == DebugOutcome.SUCCESS
        assert len(result.attempts) == 3


# ---------------------------------------------------------------------------
# Tests: LLMParseError — max 1 retry
# ---------------------------------------------------------------------------

class TestDebuggerLLMParseError:
    """LLMParseError should allow at most 1 retry before halting."""

    @patch("utils.config.settings")
    def test_llm_parse_error_halts_after_two_attempts(self, mock_settings: MagicMock) -> None:
        """LLM parse errors should halt after the second attempt."""
        mock_settings.MAX_RETRIES = 3

        gen = MagicMock(spec=SQLGenerator)
        gen.generate_sql.side_effect = [
            LLMParseError("Empty response"),
            LLMParseError("Still empty"),
            "SELECT 1;",  # should never be reached
        ]

        exec_mock = MagicMock(spec=QueryExecutor)
        validator = SQLValidator(dialect="sqlite")

        debugger = Debugger(sql_generator=gen, executor=exec_mock, validator=validator)
        result = debugger.run(
            schema={"employees": {"id": "INTEGER"}},
            question="test question",
        )

        assert result.outcome == DebugOutcome.UNRECOVERABLE_ERROR
        assert len(result.attempts) == 2
        assert result.final_error is not None
        exec_mock.execute.assert_not_called()


# ---------------------------------------------------------------------------
# Tests: RuntimeSQLError — max 1 retry
# ---------------------------------------------------------------------------

class TestDebuggerRuntimeSQLError:
    """RuntimeSQLError should retry once, then halt."""

    @patch("utils.config.settings")
    def test_runtime_error_halts_after_retry(self, mock_settings: MagicMock) -> None:
        """Runtime errors should halt after the second attempt."""
        mock_settings.MAX_RETRIES = 3

        gen = MagicMock(spec=SQLGenerator)
        gen.generate_sql.return_value = "SELECT 100 / 0;"
        gen.correct_sql.return_value = "SELECT 100 / 0;"  # still bad

        exec_mock = MagicMock(spec=QueryExecutor)
        exec_mock.execute.side_effect = [
            RuntimeSQLError("division by zero"),
            RuntimeSQLError("division by zero"),
        ]

        validator = SQLValidator(dialect="sqlite")
        debugger = Debugger(sql_generator=gen, executor=exec_mock, validator=validator)
        result = debugger.run(
            schema={"employees": {"id": "INTEGER"}},
            question="test question",
        )

        assert result.outcome == DebugOutcome.UNRECOVERABLE_ERROR


# ---------------------------------------------------------------------------
# Tests: Max retries exceeded
# ---------------------------------------------------------------------------

class TestDebuggerMaxRetries:
    """Loop should stop after MAX_RETRIES regardless of error type."""

    @patch("utils.config.settings")
    def test_max_retries_exceeded(self, mock_settings: MagicMock) -> None:
        """After 3 failed attempts with schema mismatch, stop."""
        mock_settings.MAX_RETRIES = 3

        gen = MagicMock(spec=SQLGenerator)
        gen.generate_sql.return_value = "SELECT * FROM bad_table;"
        gen.correct_sql.return_value = "SELECT * FROM bad_table;"  # never fixes

        exec_mock = MagicMock(spec=QueryExecutor)
        exec_mock.execute.side_effect = SchemaMismatchError("no such table: bad_table")

        validator = SQLValidator(dialect="sqlite")
        debugger = Debugger(sql_generator=gen, executor=exec_mock, validator=validator)
        result = debugger.run(
            schema={"employees": {"id": "INTEGER"}},
            question="test question",
        )

        assert result.outcome == DebugOutcome.MAX_RETRIES_EXCEEDED
        assert len(result.attempts) == 3
