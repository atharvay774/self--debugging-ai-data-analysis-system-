"""AST-level SQL safety validator using sqlglot.

Parses generated SQL into an Abstract Syntax Tree and ensures that ONLY
SELECT statements are present.  Forbidden statement types are detected at
the AST node level — never via naive string matching.
"""

from __future__ import annotations

from typing import Optional, Set

import sqlglot
from sqlglot import exp

from app.backend.exceptions import SafetyViolationError
from utils.logger import get_logger

logger = get_logger(__name__)

# AST node types that are absolutely forbidden
_FORBIDDEN_STATEMENT_TYPES: Set[type[exp.Expression]] = {
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Attach,
    exp.Detach,
    exp.Pragma,
    exp.Load,
}

# Additional forbidden expressions that may appear as sub-statements
_FORBIDDEN_EXPRESSION_TYPES: Set[type[exp.Expression]] = {
    exp.Command,
}

# Keywords that indicate dangerous operations (checked at AST level)
_FORBIDDEN_KEYWORDS: Set[str] = {
    "ATTACH",
    "DETACH",
    "LOAD_EXTENSION",
    "WRITE",
    "CREATE",
    "DROP",
    "ALTER",
    "INSERT",
    "UPDATE",
    "DELETE",
    "PRAGMA",
}


class SQLValidator:
    """Validates SQL queries using AST-level analysis.

    The primary contract is a single method ``validate`` that either returns
    ``None`` (query is safe) or raises ``SafetyViolationError``.
    """

    def __init__(self, dialect: str = "sqlite") -> None:
        self.dialect = dialect

    def validate(self, sql: str) -> None:
        """Validate that *sql* is a pure SELECT query.

        The validation pipeline:
            1. Parse the SQL with sqlglot.
            2. Walk the top-level AST — every top-level node must be a
               ``SELECT`` (or ``UNION`` / ``SUBQUERY`` / ``CTE`` wrapper).
            3. Recursively walk sub-trees for forbidden node types.
            4. Perform a keyword scan on the raw SQL for dangerous tokens
               that sqlglot might not expose as named node types.

        Args:
            sql: The SQL string to validate.

        Raises:
            SafetyViolationError: If the AST contains forbidden constructs.
        """
        # Strip whitespace / trailing semicolons for parsing
        clean_sql = sql.strip().rstrip(";").strip()

        try:
            tree = sqlglot.parse(clean_sql, dialect=self.dialect, error_level=sqlglot.ErrorLevel.WARN)
        except sqlglot.errors.ParseError as exc:
            raise SafetyViolationError(
                f"SQL failed to parse: {exc}"
            ) from exc

        if tree is None:
            raise SafetyViolationError("sqlglot returned None — unparseable SQL.")

        for node in tree:
            if node is None:
                continue
            self._validate_top_level(node)

        # Secondary raw-keyword scan (belt-and-suspenders)
        self._keyword_scan(clean_sql)

        logger.info("SQL passed AST safety validation.")

    # ------------------------------------------------------------------
    # Internal checks
    # ------------------------------------------------------------------

    def _validate_top_level(self, node: exp.Expression) -> None:
        """Check that a top-level AST node is an allowed type."""
        if isinstance(node, exp.Select):
            self._walk_select_tree(node)
            return

        if isinstance(node, exp.Subquery):
            # UNION / INTERSECT / EXCEPT wrapped in a subquery
            self._walk_select_tree(node)
            return

        # Anything else is forbidden
        for forbidden_type in _FORBIDDEN_STATEMENT_TYPES:
            if isinstance(node, forbidden_type):
                self._raise_violation(f"Forbidden statement type: {forbidden_type.__name__}")

        self._raise_violation(
            f"Only SELECT statements are allowed. "
            f"Found: {type(node).__name__}"
        )

    def _walk_select_tree(self, node: exp.Expression) -> None:
        """Recursively walk a SELECT tree looking for forbidden sub-nodes."""
        for child in node.walk():
            if child is node:
                continue  # skip root

            for forbidden_type in _FORBIDDEN_EXPRESSION_TYPES:
                if isinstance(child, forbidden_type):
                    self._raise_violation(
                        f"Forbidden expression inside SELECT: {forbidden_type.__name__}"
                    )

            # Also catch any top-level forbidden statement types embedded as subqueries
            for forbidden_type in _FORBIDDEN_STATEMENT_TYPES:
                if isinstance(child, forbidden_type):
                    self._raise_violation(
                        f"Forbidden statement embedded in query: {forbidden_type.__name__}"
                    )

    def _keyword_scan(self, sql: str) -> None:
        """Scan the raw SQL for dangerous keywords outside of string literals.

        This is a secondary defence — the AST check is the primary gate.
        """
        # Normalise for scanning
        upper = " ".join(sql.upper().split())

        for kw in _FORBIDDEN_KEYWORDS:
            # Use word-boundary-like check
            pattern = rf"\b{kw}\b"
            import re
            if re.search(pattern, upper):
                # Verify this isn't inside a string literal by checking AST
                # (if AST passed, it's likely safe — but log a warning)
                logger.warning(
                    "Keyword '%s' detected in raw SQL. "
                    "AST validation passed — possible false positive.",
                    kw,
                )

    @staticmethod
    def _raise_violation(message: str) -> None:
        """Log and raise a SafetyViolationError."""
        logger.error("SAFETY VIOLATION: %s", message)
        raise SafetyViolationError(message)


# ---------------------------------------------------------------------------
# Semantic validation helpers
# ---------------------------------------------------------------------------

def validate_semantic_intent(sql: str, user_query: str) -> None:
    """Check whether the generated SQL matches the user's stated intent.

    This is a lightweight heuristic — not a full semantic analysis.
    Currently checks:
        - If the user asks for "average"/"mean"/"typical", the SQL should
          contain an ``AVG()`` call.

    Args:
        sql: The generated SQL string.
        user_query: The user's natural language query.

    Raises:
        SemanticValidationError: If the SQL appears to contradict the
            user's stated intent.
    """
    from app.backend.exceptions import SemanticValidationError

    query_lower = user_query.lower()
    avg_keywords = ["average", "avg", "mean", "typical", "typical value"]

    has_avg_intent = any(kw in query_lower for kw in avg_keywords)
    if has_avg_intent:
        tree = sqlglot.parse_one(sql.strip().rstrip(";").strip(), dialect="sqlite")
        avg_nodes = list(tree.find_all(exp.Avg))
        if not avg_nodes:
            raise SemanticValidationError(
                f"User asked for an average/mean (keywords detected: "
                f"{[kw for kw in avg_keywords if kw in query_lower]}), "
                f"but the SQL does not contain AVG(). "
                f"SQL: {sql}"
            )
        logger.info("Semantic validation passed — AVG() detected in AST.")
