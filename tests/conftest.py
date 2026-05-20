"""Shared test fixtures, mock helpers, and configuration.

All tests use ``unittest`` with ``unittest.mock`` — no real API calls.
"""

from __future__ import annotations

import sqlite3
import unittest
from dataclasses import dataclass
from typing import Any, Optional
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from app.backend.executor import QueryExecutor
from app.backend.schema_processor import SchemaProcessor
from app.backend.sql_generator import SQLGenerator
from app.backend.validator import SQLValidator


# ---------------------------------------------------------------------------
# Sample data for tests
# ---------------------------------------------------------------------------

SAMPLE_DF = pd.DataFrame(
    {
        "id": [1, 2, 3, 4, 5],
        "name": ["Alice", "Bob", "Charlie", "Diana", "Eve"],
        "age": [30, 25, 35, "N/A", 28],
        "salary": [70000, 55000, 85000, 62000, 78000],
        "department": ["Engineering", "Sales", "Engineering", "HR", "Sales"],
    }
)

SAMPLE_DIRTY_DF = pd.DataFrame(
    {
        "col_int": [1, 2, 3, "N/A", "null"],
        "col_str": ["a", "NaN", "c", "-", "f"],
        "col_float": [1.1, "N/A", 3.3, "nan", 5.5],
        "col_mixed": [123, "abc", 456, "def", 789],
    }
)

SAMPLE_SCHEMA = {
    "employees": {
        "id": "INTEGER",
        "name": "TEXT",
        "age": "INTEGER",
        "salary": "REAL",
        "department": "TEXT",
    }
}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_df() -> pd.DataFrame:
    """Return a clean sample DataFrame for testing."""
    return SAMPLE_DF.copy()


@pytest.fixture
def dirty_df() -> pd.DataFrame:
    """Return a DataFrame with NULL variants and mixed types."""
    return SAMPLE_DIRTY_DF.copy()


@pytest.fixture
def sample_schema() -> dict[str, dict[str, str]]:
    """Return a sample database schema dict."""
    return SAMPLE_SCHEMA.copy()


@pytest.fixture
def sqlite_conn() -> sqlite3.Connection:
    """Create an in-memory SQLite connection with sample data."""
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    SAMPLE_DF.to_sql("employees", conn, if_exists="replace", index=False)
    yield conn
    conn.close()


@pytest.fixture
def validator() -> SQLValidator:
    """Return a SQLValidator instance."""
    return SQLValidator(dialect="sqlite")


@pytest.fixture
def executor(sqlite_conn: sqlite3.Connection) -> QueryExecutor:
    """Return a QueryExecutor wired to the test SQLite connection."""
    return QueryExecutor(sqlite_conn)


@pytest.fixture
def mock_groq_response(sql: str) -> MagicMock:
    """Create a mock Groq API response containing the given SQL.

    Args:
        sql: The SQL string to embed in the mock response.

    Returns:
        A MagicMock mimicking ``groq.ChatCompletion`` response.
    """
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = f"```sql\n{sql}\n```"
    return mock_response


@pytest.fixture
def mock_groq_client(mock_groq_response: MagicMock) -> MagicMock:
    """Create a mock Groq client that returns the given response.

    Args:
        mock_groq_response: The pre-built mock response.

    Returns:
        A MagicMock of ``groq.Groq``.
    """
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = mock_groq_response
    return mock_client


@pytest.fixture
def schema_processor() -> SchemaProcessor:
    """Return a fresh SchemaProcessor instance."""
    return SchemaProcessor()


# ---------------------------------------------------------------------------
# Helper: create a mock Groq client with a custom response builder
# ---------------------------------------------------------------------------

@dataclass
class MockGroqFixture:
    """Convenience bundle for tests that need to control mock responses."""

    client: MagicMock
    responses: list[MagicMock]

    def set_next_response(self, content: str) -> None:
        """Queue a new mock response for the next API call.

        Args:
            content: The raw text content the mock should return.
        """
        mock_resp = MagicMock()
        mock_resp.choices = [MagicMock()]
        mock_resp.choices[0].message.content = content
        self.responses.append(mock_resp)
        # Reset side_effect to consume responses in order
        self.client.chat.completions.create.side_effect = self.responses[:]


def create_mock_groq_client() -> MockGroqFixture:
    """Create a mock Groq client with controllable responses.

    Returns:
        A ``MockGroqFixture`` with a ``client`` and ``set_next_response`` method.
    """
    mock_client = MagicMock()
    return MockGroqFixture(client=mock_client, responses=[])
