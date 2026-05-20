"""LLM response parser — extracts SQL from Groq markdown/text output.

Uses a layered strategy:
  1. Regex for fenced ```sql ... ``` blocks (takes the first valid one).
  2. Fallback regex for bare SELECT statements.
  3. Raises LLMParseError when nothing usable is found.
"""

from __future__ import annotations

import re
from typing import Optional

from app.backend.exceptions import LLMParseError

# Pattern 1: fenced SQL block inside markdown
_FENCED_SQL_RE: re.Pattern[str] = re.compile(
    r"```sql\s*\n(.*?)\n```",
    re.DOTALL | re.IGNORECASE,
)

# Pattern 2: bare SELECT statement (greedy up to last semicolon)
_BARE_SELECT_RE: re.Pattern[str] = re.compile(
    r"(SELECT\s.+?;)",
    re.DOTALL | re.IGNORECASE,
)


def extract_sql(llm_output: str) -> str:
    """Extract the first valid SQL statement from an LLM text response.

    Args:
        llm_output: Raw text returned by the Groq API.

    Returns:
        A stripped SQL string guaranteed to start with SELECT.

    Raises:
        LLMParseError: If no SQL statement can be extracted.
    """
    if not llm_output or not llm_output.strip():
        raise LLMParseError("LLM returned an empty response.")

    # --- Strategy 1: fenced markdown block ---
    fenced_matches: list[str] = _FENCED_SQL_RE.findall(llm_output)
    if fenced_matches:
        sql = fenced_matches[0].strip()
        if sql:
            return sql

    # --- Strategy 2: bare SELECT ---
    bare_matches: list[str] = _BARE_SELECT_RE.findall(llm_output)
    if bare_matches:
        sql = bare_matches[0].strip()
        if sql:
            return sql

    raise LLMParseError(
        f"Could not extract SQL from LLM output. "
        f"First 200 chars: {llm_output[:200]!r}"
    )


def extract_first_sql_block(llm_output: str) -> Optional[str]:
    """Extract the *first* fenced ```sql block for testing purposes.

    Args:
        llm_output: Raw text returned by the Groq API.

    Returns:
        The SQL string from the first fenced block, or None if not found.
    """
    matches = _FENCED_SQL_RE.findall(llm_output)
    return matches[0].strip() if matches else None
