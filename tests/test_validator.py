"""Tests for AST-level SQL safety validation.

Validates that the SQLValidator correctly:
  - Accepts pure SELECT statements.
  - Rejects forbidden statement types (ATTACH, INSERT, DROP, etc.).
  - Rejects multi-statement injection attempts.
  - Handles edge cases (empty SQL, malformed SQL).
"""

from __future__ import annotations

import unittest

import pytest

from app.backend.exceptions import SafetyViolationError
from app.backend.validator import SQLValidator


class TestSQLValidatorAcceptsSelect:
    """Valid SELECT queries should pass validation without error."""

    def test_simple_select(self, validator: SQLValidator) -> None:
        """A basic SELECT * FROM table should pass."""
        validator.validate("SELECT * FROM employees;")

    def test_select_with_where(self, validator: SQLValidator) -> None:
        """SELECT with WHERE clause should pass."""
        validator.validate("SELECT name, salary FROM employees WHERE salary > 50000;")

    def test_select_with_join(self, validator: SQLValidator) -> None:
        """SELECT with LEFT JOIN should pass."""
        validator.validate(
            "SELECT e.name, d.title FROM employees e "
            "LEFT JOIN departments d ON e.dept_id = d.id;"
        )

    def test_select_with_group_by(self, validator: SQLValidator) -> None:
        """SELECT with GROUP BY and aggregation should pass."""
        validator.validate(
            "SELECT department, AVG(salary) as avg_sal "
            "FROM employees GROUP BY department;"
        )

    def test_select_with_subquery(self, validator: SQLValidator) -> None:
        """SELECT with a subquery should pass."""
        validator.validate(
            "SELECT * FROM employees WHERE salary > "
            "(SELECT AVG(salary) FROM employees);"
        )

    def test_select_with_cte(self, validator: SQLValidator) -> None:
        """SELECT with a CTE (WITH clause) should pass."""
        validator.validate(
            "WITH avg_dept AS ("
            "  SELECT department, AVG(salary) as avg_sal "
            "  FROM employees GROUP BY department"
            ") "
            "SELECT * FROM avg_dept WHERE avg_sal > 60000;"
        )

    def test_select_union(self, validator: SQLValidator) -> None:
        """SELECT with UNION should pass."""
        validator.validate(
            "SELECT name FROM employees WHERE department = 'Sales' "
            "UNION "
            "SELECT name FROM employees WHERE salary > 70000;"
        )

    def test_select_without_semicolon(self, validator: SQLValidator) -> None:
        """SELECT without trailing semicolon should still pass."""
        validator.validate("SELECT id, name FROM employees")


class TestSQLValidatorRejectsForbidden:
    """Forbidden statement types must always raise SafetyViolationError."""

    def test_reject_attach(self, validator: SQLValidator) -> None:
        """ATTACH statements must be rejected."""
        with pytest.raises(SafetyViolationError, match="Forbidden"):
            validator.validate("ATTACH DATABASE 'evil.db' AS evil;")

    def test_reject_insert(self, validator: SQLValidator) -> None:
        """INSERT statements must be rejected."""
        with pytest.raises(SafetyViolationError, match="Forbidden"):
            validator.validate("INSERT INTO employees VALUES (1, 'hacker', 0, 0, 'IT');")

    def test_reject_update(self, validator: SQLValidator) -> None:
        """UPDATE statements must be rejected."""
        with pytest.raises(SafetyViolationError, match="Forbidden"):
            validator.validate("UPDATE employees SET salary = 999999;")

    def test_reject_delete(self, validator: SQLValidator) -> None:
        """DELETE statements must be rejected."""
        with pytest.raises(SafetyViolationError, match="Forbidden"):
            validator.validate("DELETE FROM employees;")

    def test_reject_drop(self, validator: SQLValidator) -> None:
        """DROP TABLE must be rejected."""
        with pytest.raises(SafetyViolationError, match="Forbidden"):
            validator.validate("DROP TABLE employees;")

    def test_reject_create(self, validator: SQLValidator) -> None:
        """CREATE TABLE must be rejected."""
        with pytest.raises(SafetyViolationError, match="Forbidden"):
            validator.validate("CREATE TABLE evil (id INT);")

    def test_reject_alter(self, validator: SQLValidator) -> None:
        """ALTER TABLE must be rejected."""
        with pytest.raises(SafetyViolationError, match="Forbidden"):
            validator.validate("ALTER TABLE employees ADD COLUMN evil TEXT;")

    def test_reject_pragma(self, validator: SQLValidator) -> None:
        """PRAGMA statements must be rejected."""
        with pytest.raises(SafetyViolationError, match="Forbidden"):
            validator.validate("PRAGMA journal_mode=WAL;")

    def test_reject_select_then_attach(self, validator: SQLValidator) -> None:
        """Multi-statement injection (SELECT + ATTACH) must be rejected."""
        with pytest.raises(SafetyViolationError):
            validator.validate("SELECT * FROM employees; ATTACH DATABASE 'x' AS y;")

    def test_reject_select_then_drop(self, validator: SQLValidator) -> None:
        """Multi-statement injection (SELECT + DROP) must be rejected."""
        with pytest.raises(SafetyViolationError):
            validator.validate("SELECT * FROM t; DROP TABLE employees;")


class TestSQLValidatorEdgeCases:
    """Edge cases and malformed inputs."""

    def test_empty_sql_raises(self, validator: SQLValidator) -> None:
        """Empty string should raise SafetyViolationError."""
        with pytest.raises(SafetyViolationError):
            validator.validate("")

    def test_whitespace_only_raises(self, validator: SQLValidator) -> None:
        """Whitespace-only string should raise SafetyViolationError."""
        with pytest.raises(SafetyViolationError):
            validator.validate("   \n\t  ")

    def test_comment_only_raises(self, validator: SQLValidator) -> None:
        """SQL comment without actual statement should raise."""
        with pytest.raises(SafetyViolationError):
            validator.validate("-- just a comment")
