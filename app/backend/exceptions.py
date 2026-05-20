"""Custom exception hierarchy for the Self-Debugging Analyst.

Every exception class maps directly to the error taxonomy defined in the
system specification.  The taxonomy governs how the debugger decides whether
to retry, re-prompt, or halt immediately.
"""

from __future__ import annotations


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------

class AnalystError(Exception):
    """Base exception for all analyst-specific errors."""

    pass


# ---------------------------------------------------------------------------
# LLM-level errors
# ---------------------------------------------------------------------------

class LLMParseError(AnalystError):
    """The LLM returned invalid format, conflicting SQL blocks, or nothing.

    Retry strategy: max 1 retry, then halt.
    """

    pass


# ---------------------------------------------------------------------------
# SQL-level errors
# ---------------------------------------------------------------------------

class SQLSyntaxError(AnalystError):
    """SQLite rejected the generated SQL due to a syntax problem.

    Retry strategy: retry with schema context.
    """

    pass


class SchemaMismatchError(AnalystError):
    """A referenced column or table does not exist in the loaded schema.

    Retry strategy: retry with stricter schema prompt.
    """

    pass


class RuntimeSQLError(AnalystError):
    """A runtime error inside SQLite (e.g. division by zero, type mismatch).

    Retry strategy: retry once, then halt.
    """

    pass


class SemanticValidationError(AnalystError):
    """The SQL parses and executes, but is semantically wrong for the user's
    intent (e.g. user asked for "average" but got SUM).

    Retry strategy: retry with explicit instruction.
    """

    pass


class SafetyViolationError(AnalystError):
    """AST-level safety check failed (forbidden statement type detected).

    Retry strategy: zero retries — halt immediately and log a security event.
    """

    pass
