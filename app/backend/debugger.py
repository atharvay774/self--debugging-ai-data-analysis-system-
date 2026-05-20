"""Self-debugging retry loop with error taxonomy-driven state machine.

This module implements the core "generate → validate → execute → debug → retry"
cycle.  Each exception type in the taxonomy has explicit rules for whether the
loop should continue or halt immediately.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, Optional

import pandas as pd

from app.backend.exceptions import (
    AnalystError,
    LLMParseError,
    RuntimeSQLError,
    SafetyViolationError,
    SchemaMismatchError,
    SemanticValidationError,
    SQLSyntaxError,
)
from app.backend.executor import QueryExecutor
from app.backend.sql_generator import SQLGenerator
from app.backend.validator import SQLValidator, validate_semantic_intent
from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


class DebugOutcome(Enum):
    """Terminal states of the debugging loop."""

    SUCCESS = "success"
    MAX_RETRIES_EXCEEDED = "max_retries_exceeded"
    UNRECOVERABLE_ERROR = "unrecoverable_error"
    SAFETY_VIOLATION = "safety_violation"


@dataclass
class AttemptRecord:
    """A single attempt within the debugging loop."""

    attempt_number: int
    timestamp: str
    sql: str
    status: str  # "generated", "validated", "executed", "failed"
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    result_rows: int = 0
    truncated: bool = False


@dataclass
class DebugResult:
    """The complete outcome of the debugging pipeline."""

    outcome: DebugOutcome
    df: Optional[pd.DataFrame] = None
    sql: Optional[str] = None
    truncated: bool = False
    attempts: list[AttemptRecord] = field(default_factory=list)
    final_error: Optional[str] = None
    query_explanation: Optional[str] = None


class Debugger:
    """Taxonomy-driven self-debugging loop.

    Coordinates SQL generation, AST validation, semantic validation,
    execution, and error-driven retry.

    Attributes:
        sql_generator: The LLM-based SQL generator.
        executor: The SQLite query executor.
        validator: The AST-level SQL validator.
        max_retries: Maximum retry attempts (from settings).
    """

    def __init__(
        self,
        sql_generator: SQLGenerator,
        executor: QueryExecutor,
        validator: Optional[SQLValidator] = None,
    ) -> None:
        self.sql_generator = sql_generator
        self.executor = executor
        self.validator = validator or SQLValidator(dialect="sqlite")
        self.max_retries: int = settings.MAX_RETRIES

    def run(
        self,
        schema: dict[str, dict[str, str]],
        question: str,
        samples: Optional[dict[str, list[dict[str, Any]]]] = None,
    ) -> DebugResult:
        """Execute the full generate-validate-execute-debug loop.

        Args:
            schema: Database schema mapping.
            question: The user's natural language question.
            samples: Optional sample data rows.

        Returns:
            A ``DebugResult`` with either a successful DataFrame or
            error details.
        """
        result = DebugResult(outcome=DebugOutcome.MAX_RETRIES_EXCEEDED)
        previous_sql: Optional[str] = None

        for attempt in range(1, self.max_retries + 1):
            logger.info("=== Debug attempt %d/%d ===", attempt, self.max_retries)

            record = AttemptRecord(
                attempt_number=attempt,
                timestamp=datetime.now(timezone.utc).isoformat(),
                sql="",
                status="generated",
            )

            try:
                # --- Step 1: Generate (or correct) SQL ---
                if attempt == 1 and previous_sql is None:
                    sql = self.sql_generator.generate_sql(
                        schema=schema,
                        question=question,
                        samples=samples,
                    )
                else:
                    # This branch is reached on retry; the specific correction
                    # call is made by the error handler below — but as a
                    # fallback, regenerate from scratch.
                    sql = self.sql_generator.generate_sql(
                        schema=schema,
                        question=question,
                        samples=samples,
                    )

                record.sql = sql
                logger.info("Generated SQL (attempt %d): %s", attempt, sql[:200])

                # --- Step 2: AST Safety Validation ---
                record.status = "validating"
                self.validator.validate(sql)
                record.status = "validated"

                # --- Step 3: Semantic Validation ---
                validate_semantic_intent(sql, question)

                # --- Step 4: Execute ---
                record.status = "executing"
                df, truncated = self.executor.execute(sql)
                record.status = "executed"
                record.result_rows = len(df)
                record.truncated = truncated

                # --- Success ---
                result.outcome = DebugOutcome.SUCCESS
                result.df = df
                result.sql = sql
                result.truncated = truncated
                result.attempts.append(record)
                logger.info("Query succeeded on attempt %d (%d rows).", attempt, len(df))
                break

            except SafetyViolationError as exc:
                # ZERO retries — halt immediately
                record.status = "failed"
                record.error_type = "SafetyViolationError"
                record.error_message = str(exc)
                result.attempts.append(record)
                result.outcome = DebugOutcome.SAFETY_VIOLATION
                result.final_error = f"SAFETY VIOLATION: {exc}"
                logger.error("Safety violation detected — halting immediately.")
                break

            except SemanticValidationError as exc:
                record.status = "failed"
                record.error_type = "SemanticValidationError"
                record.error_message = str(exc)
                result.attempts.append(record)

                if attempt < self.max_retries:
                    logger.info("Semantic validation failed — will retry with correction.")
                    previous_sql = record.sql
                    # Generate a semantic correction
                    try:
                        sql = self.sql_generator.correct_semantic(
                            schema=schema,
                            previous_sql=record.sql,
                            issue=str(exc),
                            question=question,
                        )
                    except Exception as corr_exc:
                        logger.error("Semantic correction failed: %s", corr_exc)
                else:
                    result.outcome = DebugOutcome.MAX_RETRIES_EXCEEDED
                    result.final_error = f"Semantic validation failed after {self.max_retries} attempts: {exc}"

            except SchemaMismatchError as exc:
                record.status = "failed"
                record.error_type = "SchemaMismatchError"
                record.error_message = str(exc)
                result.attempts.append(record)

                if attempt < self.max_retries:
                    logger.info("Schema mismatch — will retry with correction.")
                    try:
                        sql = self.sql_generator.correct_sql(
                            schema=schema,
                            failed_sql=record.sql,
                            error_message=str(exc),
                        )
                    except Exception as corr_exc:
                        logger.error("SQL correction failed: %s", corr_exc)
                else:
                    result.outcome = DebugOutcome.MAX_RETRIES_EXCEEDED
                    result.final_error = f"Schema mismatch persisted after {self.max_retries} attempts: {exc}"

            except SQLSyntaxError as exc:
                record.status = "failed"
                record.error_type = "SQLSyntaxError"
                record.error_message = str(exc)
                result.attempts.append(record)

                if attempt < self.max_retries:
                    logger.info("SQL syntax error — will retry with correction.")
                    try:
                        sql = self.sql_generator.correct_sql(
                            schema=schema,
                            failed_sql=record.sql,
                            error_message=str(exc),
                        )
                    except Exception as corr_exc:
                        logger.error("SQL correction failed: %s", corr_exc)
                else:
                    result.outcome = DebugOutcome.MAX_RETRIES_EXCEEDED
                    result.final_error = f"SQL syntax errors persisted after {self.max_retries} attempts: {exc}"

            except RuntimeSQLError as exc:
                record.status = "failed"
                record.error_type = "RuntimeSQLError"
                record.error_message = str(exc)
                result.attempts.append(record)

                # Retry only once for runtime errors
                if attempt < self.max_retries and attempt == 1:
                    logger.info("Runtime SQL error — single retry allowed.")
                    try:
                        sql = self.sql_generator.correct_sql(
                            schema=schema,
                            failed_sql=record.sql,
                            error_message=str(exc),
                        )
                    except Exception as corr_exc:
                        logger.error("SQL correction failed: %s", corr_exc)
                else:
                    result.outcome = DebugOutcome.UNRECOVERABLE_ERROR
                    result.final_error = f"Runtime error unrecoverable: {exc}"
                    break

            except LLMParseError as exc:
                record.status = "failed"
                record.error_type = "LLMParseError"
                record.error_message = str(exc)
                result.attempts.append(record)

                # Max 1 retry for parse errors
                if attempt == 1:
                    logger.info("LLM parse error — single retry allowed.")
                else:
                    result.outcome = DebugOutcome.UNRECOVERABLE_ERROR
                    result.final_error = f"LLM repeatedly returned invalid format: {exc}"
                    break

            except AnalystError as exc:
                record.status = "failed"
                record.error_type = type(exc).__name__
                record.error_message = str(exc)
                result.attempts.append(record)
                result.outcome = DebugOutcome.UNRECOVERABLE_ERROR
                result.final_error = f"Unrecoverable analyst error: {exc}"
                break

            except Exception as exc:
                record.status = "failed"
                record.error_type = type(exc).__name__
                record.error_message = str(exc)
                result.attempts.append(record)
                result.outcome = DebugOutcome.UNRECOVERABLE_ERROR
                result.final_error = f"Unexpected error: {exc}"
                logger.error("Unexpected error in debug loop: %s", exc, exc_info=True)
                break

        return result
