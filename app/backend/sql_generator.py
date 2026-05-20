"""SQL generation via the Groq API.

Constructs a structured prompt with the database schema and sample data,
sends it to the configured Groq model, and returns the generated SQL string.
"""

from __future__ import annotations

from typing import Any, Optional

from groq import Groq

from utils.config import settings
from utils.logger import get_logger
from utils.response_parser import extract_sql

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# System prompt template
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT: str = (
    "You are an expert SQLite query generator. Your SOLE task is to convert "
    "a natural-language question into a single, valid SQLite SELECT statement.\n\n"
    "RULES:\n"
    "1. Return ONLY the SQL inside a ```sql block. No explanations, no markdown.\n"
    "2. Use ONLY the tables and columns provided in the schema.\n"
    "3. SQLite does NOT support RIGHT JOIN or FULL OUTER JOIN — use LEFT JOIN instead.\n"
    "4. For date operations use strftime('%Y-%m-%d', column_name).\n"
    "5. Always include a LIMIT clause (default 100) unless the user requests otherwise.\n"
    "6. Use proper SQLite string quoting (single quotes).\n"
    "7. Handle NULL values with COALESCE or IS NULL as appropriate.\n"
)

_USER_PROMPT_TEMPLATE: str = (
    "## Database Schema\n"
    "{schema_text}\n\n"
    "## Sample Data\n"
    "{sample_text}\n\n"
    "## User Question\n"
    "{question}\n\n"
    "Generate the SQLite SELECT query that answers this question. "
    "Return ONLY the SQL inside a ```sql block."
)

_CORRECTION_PROMPT_TEMPLATE: str = (
    "## Database Schema\n"
    "{schema_text}\n\n"
    "## Previous (Failed) SQL\n"
    "```sql\n"
    "{failed_sql}\n"
    "```\n\n"
    "## Error Message\n"
    "{error_message}\n\n"
    "The previous SQL failed with the above error. Fix it strictly using "
    "the provided schema. Return ONLY the corrected SQL inside a ```sql block."
)

_SEMANTIC_CORRECTION_TEMPLATE: str = (
    "## Database Schema\n"
    "{schema_text}\n\n"
    "## Previous SQL\n"
    "```sql\n"
    "{previous_sql}\n"
    "```\n\n"
    "## Issue\n"
    "{issue}\n\n"
    "## User Question\n"
    "{question}\n\n"
    "Fix the SQL to correctly address the user's question. "
    "Return ONLY the corrected SQL inside a ```sql block."
)


def _format_schema(schema: dict[str, dict[str, str]]) -> str:
    """Pretty-print a schema dict for inclusion in a prompt."""
    lines: list[str] = []
    for table, columns in schema.items():
        lines.append(f"### Table: {table}")
        for col, dtype in columns.items():
            lines.append(f"  - {col} ({dtype})")
    return "\n".join(lines)


def _format_samples(samples: dict[str, list[dict[str, Any]]]) -> str:
    """Pretty-print sample rows for inclusion in a prompt."""
    import json
    lines: list[str] = []
    for table, rows in samples.items():
        lines.append(f"### Table: {table}")
        lines.append("```json")
        lines.append(json.dumps(rows, indent=2, default=str))
        lines.append("```")
    return "\n".join(lines)


class SQLGenerator:
    """Generates and corrects SQL via the Groq LLM API.

    Attributes:
        client: The Groq SDK client.
        model: The model identifier to use.
    """

    def __init__(
        self,
        client: Optional[Groq] = None,
        model: Optional[str] = None,
    ) -> None:
        self.client = client or Groq(api_key=settings.GROQ_API_KEY)
        self.model = model or settings.GROQ_MODEL

    def generate_sql(
        self,
        schema: dict[str, dict[str, str]],
        question: str,
        samples: Optional[dict[str, list[dict[str, Any]]]] = None,
    ) -> str:
        """Generate SQL from a natural-language question.

        Args:
            schema: The database schema mapping.
            question: The user's natural language question.
            samples: Optional sample data for context.

        Returns:
            The extracted SQL string.

        Raises:
            LLMParseError: If the LLM output cannot be parsed into SQL.
        """
        schema_text = _format_schema(schema)
        sample_text = (
            _format_samples(samples) if samples else "(No sample data available)"
        )

        user_prompt = _USER_PROMPT_TEMPLATE.format(
            schema_text=schema_text,
            sample_text=sample_text,
            question=question,
        )

        logger.info("Sending SQL generation request to Groq (%s)", self.model)
        raw_response = self._call_groq(user_prompt)
        logger.debug("Groq raw response: %s", raw_response[:500])

        return extract_sql(raw_response)

    def correct_sql(
        self,
        schema: dict[str, dict[str, str]],
        failed_sql: str,
        error_message: str,
    ) -> str:
        """Ask the LLM to fix a SQL query that failed with a known error.

        Args:
            schema: The database schema mapping.
            failed_sql: The SQL that caused the error.
            error_message: The exact error string from SQLite.

        Returns:
            The corrected SQL string.

        Raises:
            LLMParseError: If the LLM output cannot be parsed.
        """
        schema_text = _format_schema(schema)

        user_prompt = _CORRECTION_PROMPT_TEMPLATE.format(
            schema_text=schema_text,
            failed_sql=failed_sql,
            error_message=error_message,
        )

        logger.info(
            "Sending SQL correction request — error: %s",
            error_message[:100],
        )
        raw_response = self._call_groq(user_prompt)
        return extract_sql(raw_response)

    def correct_semantic(
        self,
        schema: dict[str, dict[str, str]],
        previous_sql: str,
        issue: str,
        question: str,
    ) -> str:
        """Ask the LLM to fix a semantically incorrect SQL query.

        Args:
            schema: The database schema mapping.
            previous_sql: The SQL that failed semantic validation.
            issue: Description of the semantic issue.
            question: The original user question.

        Returns:
            The corrected SQL string.

        Raises:
            LLMParseError: If the LLM output cannot be parsed.
        """
        schema_text = _format_schema(schema)

        user_prompt = _SEMANTIC_CORRECTION_TEMPLATE.format(
            schema_text=schema_text,
            previous_sql=previous_sql,
            issue=issue,
            question=question,
        )

        logger.info("Sending semantic correction request — issue: %s", issue[:100])
        raw_response = self._call_groq(user_prompt)
        return extract_sql(raw_response)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _call_groq(self, user_prompt: str) -> str:
        """Send a chat completion request to the Groq API.

        Args:
            user_prompt: The formatted user message.

        Returns:
            The raw text content of the assistant's response.

        Raises:
            RuntimeError: If the Groq API call itself fails.
        """
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.0,
                max_tokens=1024,
            )
            content = response.choices[0].message.content
            if not content:
                raise RuntimeError("Groq returned an empty response.")
            return content

        except Exception as exc:
            logger.error("Groq API call failed: %s", exc)
            raise RuntimeError(f"Groq API call failed: {exc}") from exc
