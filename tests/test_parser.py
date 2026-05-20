"""Tests for LLM response SQL extraction (response_parser.py).

Validates that:
  - Fenced ```sql ... ``` blocks are correctly extracted.
  - The first valid block is returned when multiple exist.
  - Bare SELECT fallback regex works when no fenced block is present.
  - LLMParseError is raised for empty or unparseable responses.
"""

from __future__ import annotations

import pytest

from app.backend.exceptions import LLMParseError
from utils.response_parser import extract_sql, extract_first_sql_block


class TestExtractSQLFenced:
    """Extraction of SQL from markdown fenced blocks."""

    def test_single_fenced_block(self) -> None:
        """A single ```sql block should be extracted cleanly."""
        response = "```sql\nSELECT * FROM employees;\n```"
        assert extract_sql(response) == "SELECT * FROM employees;"

    def test_fenced_block_with_surrounding_text(self) -> None:
        """Text before/after the fenced block should be ignored."""
        response = (
            "Here is your query:\n"
            "```sql\nSELECT name, age FROM employees WHERE age > 30;\n```\n"
            "Let me know if you need anything else."
        )
        assert extract_sql(response) == "SELECT name, age FROM employees WHERE age > 30;"

    def test_fenced_block_case_insensitive(self) -> None:
        "````SQL` (uppercase) should also work."""
        response = "```SQL\nSELECT 1;\n```"
        assert extract_sql(response) == "SELECT 1;"

    def test_fenced_block_with_extra_whitespace(self) -> None:
        """Extra whitespace inside the block should be preserved."""
        response = "```sql\n  SELECT   *   FROM t ;  \n```"
        assert extract_sql(response) == "SELECT   *   FROM t ;"

    def test_multiline_fenced_block(self) -> None:
        """Multi-line SQL inside a fenced block should be fully extracted."""
        response = (
            "```sql\n"
            "SELECT department,\n"
            "       COUNT(*) as cnt,\n"
            "       AVG(salary) as avg_sal\n"
            "FROM employees\n"
            "GROUP BY department\n"
            "ORDER BY avg_sal DESC;\n"
            "```"
        )
        sql = extract_sql(response)
        assert "SELECT department," in sql
        assert "GROUP BY department" in sql
        assert sql.strip().endswith("DESC;")


class TestExtractSQLMultipleBlocks:
    """When multiple SQL blocks exist, the FIRST valid one should be returned."""

    def test_two_fenced_blocks_returns_first(self) -> None:
        """Two fenced blocks → return the first."""
        response = (
            "```sql\nSELECT * FROM employees;\n```\n"
            "Alternative:\n"
            "```sql\nSELECT * FROM departments;\n```"
        )
        assert extract_sql(response) == "SELECT * FROM employees;"

    def test_extract_first_sql_block_helper(self) -> None:
        """The helper function should return the first block or None."""
        response = (
            "```sql\nSELECT 1;\n```\n"
            "```sql\nSELECT 2;\n```"
        )
        assert extract_first_sql_block(response) == "SELECT 1;"

    def test_extract_first_sql_block_no_block(self) -> None:
        """The helper should return None when no fenced block exists."""
        assert extract_first_sql_block("SELECT 42;") is None


class TestExtractSQLBareFallback:
    """Bare SELECT regex as a fallback when no fenced block is present."""

    def test_bare_select(self) -> None:
        """A bare SELECT statement without markdown fencing should be extracted."""
        response = "SELECT id, name FROM employees WHERE id = 1;"
        assert extract_sql(response) == "SELECT id, name FROM employees WHERE id = 1;"

    def test_bare_select_with_surrounding_text(self) -> None:
        """Bare SELECT mixed with prose should still be found."""
        response = "Sure! Here's the query: SELECT COUNT(*) FROM t; Hope that helps."
        assert extract_sql(response) == "SELECT COUNT(*) FROM t;"


class TestExtractSQLErrors:
    """Cases where LLMParseError must be raised."""

    def test_empty_response(self) -> None:
        """Empty string should raise LLMParseError."""
        with pytest.raises(LLMParseError):
            extract_sql("")

    def test_whitespace_only_response(self) -> None:
        """Whitespace-only response should raise LLMParseError."""
        with pytest.raises(LLMParseError):
            extract_sql("   \n\n   ")

    def test_no_sql_at_all(self) -> None:
        """Response with no SQL content should raise LLMParseError."""
        with pytest.raises(LLMParseError):
            extract_sql("I cannot answer that question. Please try again.")

    def test_only_prose_no_select(self) -> None:
        """Prose without any SELECT keyword should raise LLMParseError."""
        with pytest.raises(LLMParseError):
            extract_sql("The table has 5 columns and 100 rows of data.")

    def test_non_sql_code_block(self) -> None:
        "A ````python` block (not sql) should trigger the bare SELECT fallback."""
        response = "```python\nprint('hello')\n```"
        # No SELECT keyword, so this should raise
        with pytest.raises(LLMParseError):
            extract_sql(response)
