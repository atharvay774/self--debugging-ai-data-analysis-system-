"""Schema processor — ingests CSV/Excel files and writes them to SQLite.

Handles NULL standardisation, mixed-type coercion, and schema extraction.
"""

from __future__ import annotations

import sqlite3
from io import StringIO
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from utils.logger import get_logger

logger = get_logger(__name__)

# Variants of missing data that should be normalised to SQL NULL
_NULL_REPLACEMENTS: list[str | float] = [
    "N/A",
    "n/a",
    "NA",
    "na",
    "null",
    "NULL",
    "None",
    "none",
    "-",
    "NaN",
    "nan",
    "",
    "—",
    "–",
    "N.A.",
    "n.a.",
]


class SchemaProcessor:
    """Converts raw tabular files (CSV, Excel) into a SQLite database.

    The public workflow is:
        1. ``load_file``  — read CSV/Excel into a DataFrame.
        2. ``to_sqlite``  — normalise, coerce types, write to SQLite.
        3. ``get_schema`` — return a dict mapping table → column → SQLite type.

    Attributes:
        df: The loaded (and normalised) Pandas DataFrame.
        table_name: The SQLite table name (derived from the file stem).
        conn: Live SQLite connection (created by ``to_sqlite``).
    """

    def __init__(self) -> None:
        self.df: Optional[pd.DataFrame] = None
        self.table_name: str = "data"
        self.conn: Optional[sqlite3.Connection] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_file(self, file_path: str | Path) -> pd.DataFrame:
        """Read a CSV or Excel file into a Pandas DataFrame.

        Args:
            file_path: Path to the input file.

        Returns:
            The raw DataFrame before NULL normalisation.

        Raises:
            ValueError: If the file extension is unsupported.
        """
        file_path = Path(file_path)
        suffix = file_path.suffix.lower()

        if suffix in (".csv",):
            self.df = pd.read_csv(file_path)
        elif suffix in (".xlsx", ".xls"):
            self.df = pd.read_excel(file_path)
        else:
            raise ValueError(
                f"Unsupported file type '{suffix}'. "
                "Please upload a .csv or .xlsx file."
            )

        # Derive a safe table name from the file stem
        safe_name = file_path.stem.strip().replace(" ", "_").replace("-", "_")
        self.table_name = "".join(
            ch for ch in safe_name if ch.isalnum() or ch == "_"
        ) or "data"

        logger.info(
            "Loaded file '%s' — shape %s, table name '%s'",
            file_path.name,
            self.df.shape,
            self.table_name,
        )
        return self.df

    def to_sqlite(
        self,
        conn: Optional[sqlite3.Connection] = None,
    ) -> sqlite3.Connection:
        """Normalise the DataFrame and write it to a SQLite table.

        Steps:
            1. Standardise NULL representations to ``None``.
            2. Coerce mixed-type columns to string.
            3. Drop duplicate column names.
            4. CREATE TABLE + INSERT via ``df.to_sql``.

        Args:
            conn: An existing SQLite connection, or ``None`` to create one
                  in-memory.

        Returns:
            The active SQLite connection.
        """
        if self.df is None:
            raise RuntimeError("No data loaded. Call load_file() first.")

        df = self._standardise_nulls(self.df.copy())
        df = self._coerce_mixed_types(df)
        df = self._deduplicate_columns(df)

        if conn is not None:
            self.conn = conn
        else:
            self.conn = sqlite3.connect(":memory:", check_same_thread=False)
            self.conn.execute("PRAGMA journal_mode=WAL;")

        # Write to SQLite (replace=True to allow re-uploads)
        df.to_sql(
            self.table_name,
            self.conn,
            if_exists="replace",
            index=False,
        )

        logger.info(
            "Wrote %d rows to SQLite table '%s'",
            len(df),
            self.table_name,
        )
        return self.conn

    def get_schema(self) -> dict[str, dict[str, str]]:
        """Return the database schema as a nested dictionary.

        Format::

            {
                "table_name": {
                    "col1": "INTEGER",
                    "col2": "TEXT",
                    ...
                }
            }

        Returns:
            A mapping of table → column → SQLite affine type.
        """
        if self.conn is None:
            raise RuntimeError("No SQLite connection. Call to_sqlite() first.")

        cursor = self.conn.cursor()
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table';"
        )
        tables = [row[0] for row in cursor.fetchall()]

        schema: dict[str, dict[str, str]] = {}
        for table in tables:
            cursor.execute(f"PRAGMA table_info('{table}');")
            cols: dict[str, str] = {}
            for row in cursor.fetchall():
                cols[row[1]] = row[2].upper()
            schema[table] = cols

        logger.info("Extracted schema for %d table(s)", len(schema))
        return schema

    def get_sample_data(self, n_rows: int = 3) -> dict[str, list[dict[str, Any]]]:
        """Return a small sample of each table for prompt context.

        Args:
            n_rows: Number of rows to sample per table.

        Returns:
            Mapping of table name → list of row dicts.
        """
        if self.conn is None:
            raise RuntimeError("No SQLite connection. Call to_sqlite() first.")

        samples: dict[str, list[dict[str, Any]]] = {}
        for table in self.get_schema():
            cursor = self.conn.cursor()
            cursor.execute(f"SELECT * FROM \"{table}\" LIMIT {n_rows};")
            columns = [desc[0] for desc in cursor.description]
            rows = cursor.fetchall()
            samples[table] = [dict(zip(columns, row)) for row in rows]

        return samples

    def close(self) -> None:
        """Close the SQLite connection if open."""
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _standardise_nulls(self, df: pd.DataFrame) -> pd.DataFrame:
        """Replace all known NULL variants with ``None``."""
        for col in df.columns:
            df[col] = df[col].replace(_NULL_REPLACEMENTS, None)
        return df

    def _coerce_mixed_types(self, df: pd.DataFrame) -> pd.DataFrame:
        """If a column mixes numeric and non-numeric values, coerce to string."""
        for col in df.columns:
            inferred = pd.api.types.infer_dtype(df[col], skipna=True)
            # 'mixed', 'mixed-integer', 'mixed-integer-float', 'bytes'
            # — anything ambiguous gets stringified
            if "mixed" in inferred or inferred == "bytes":
                df[col] = df[col].astype(str).replace("nan", None)
                logger.warning(
                    "Column '%s' has mixed types — coerced to string.",
                    col,
                )
        return df

    @staticmethod
    def _deduplicate_columns(df: pd.DataFrame) -> pd.DataFrame:
        """Rename duplicate column names by appending a numeric suffix."""
        counts: dict[str, int] = {}
        new_cols: list[str] = []
        for col in df.columns:
            col_str = str(col)
            if col_str in counts:
                counts[col_str] += 1
                new_cols.append(f"{col_str}_{counts[col_str]}")
            else:
                counts[col_str] = 0
                new_cols.append(col_str)
        df.columns = new_cols
        return df
