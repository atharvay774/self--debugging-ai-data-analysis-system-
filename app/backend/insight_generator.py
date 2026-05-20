"""Insight generator — produces human-readable analysis via the Groq API.

Takes a truncated result DataFrame, converts it to CSV, and asks the LLM
to summarise the data.  Outputs a plain-English explanation and key observations.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd
from groq import Groq

from utils.config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

_INSIGHT_SYSTEM_PROMPT: str = (
    "You are a data analyst assistant. Your task is to analyse the provided "
    "CSV data and generate a concise, insightful summary.\n\n"
    "RULES:\n"
    "1. Provide 2-4 sentences summarising the overall data.\n"
    "2. Highlight key trends, patterns, or anomalies.\n"
    "3. Mention specific numbers from the data — do NOT hallucinate.\n"
    "4. Use plain English accessible to a non-technical audience.\n"
    "5. Do NOT include SQL code or technical jargon.\n"
    "6. If the data has fewer than 3 rows, simply describe what is shown.\n"
)

_INSIGHT_USER_TEMPLATE: str = (
    "## Result Data (CSV format)\n"
    "{csv_data}\n\n"
    "## Original Question\n"
    "{question}\n\n"
    "Analyse this data. Provide a summary, trends, and key observations. "
    "Do not hallucinate numbers."
)


class InsightGenerator:
    """Generates natural-language insights from query results.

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

    def generate(
        self,
        df: pd.DataFrame,
        question: str,
        max_csv_rows: int = 50,
    ) -> str:
        """Generate an insight string for the given result DataFrame.

        Args:
            df: The query result as a Pandas DataFrame.
            question: The user's original natural language question.
            max_csv_rows: Maximum rows to include in the CSV snippet
                         sent to the LLM (to stay within token limits).

        Returns:
            A plain-English insight string (2-4 sentences).
        """
        csv_snippet = df.head(max_csv_rows).to_csv(index=False)

        user_prompt = _INSIGHT_USER_TEMPLATE.format(
            csv_data=csv_snippet,
            question=question,
        )

        logger.info(
            "Generating insights for %d-row result (sending %d rows to LLM).",
            len(df),
            min(len(df), max_csv_rows),
        )

        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": _INSIGHT_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
                max_tokens=512,
            )
            content = response.choices[0].message.content
            if not content:
                return "No insight could be generated for this result."
            return content.strip()

        except Exception as exc:
            logger.error("Insight generation failed: %s", exc)
            return f"Insight generation failed: {exc}"
