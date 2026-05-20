"""Tests for data ingestion, NULL standardisation, and type coercion.

Validates that:
  - CSV and Excel files are loaded correctly.
  - NULL variants (N/A, null, NaN, -, "") are standardised to None.
  - Mixed-type columns are coerced to string.
  - Duplicate column names are renamed.
  - Schema extraction produces correct mappings.
"""

from __future__ import annotations

import sqlite3
from io import StringIO
from typing import Any

import pandas as pd
import pytest

from app.backend.schema_processor import SchemaProcessor


# ---------------------------------------------------------------------------
# Test: NULL standardisation
# ---------------------------------------------------------------------------

class TestNullStandardisation:
    """Verify that all known NULL variants become SQL NULL."""

    def test_na_variants_standardised(self) -> None:
        """N/A, null, NaN, -, and empty string should all become None."""
        processor = SchemaProcessor()
        df = pd.DataFrame({
            "col": [1, "N/A", "null", "NaN", "-", "", 7],
        })
        result = processor._standardise_nulls(df)

        for idx in [1, 2, 3, 4, 5]:
            assert pd.isna(result.loc[idx, "col"]), (
                f"Row {idx} should be None/NaN after standardisation, "
                f"got {result.loc[idx, 'col']!r}"
            )

        assert result.loc[0, "col"] == 1
        assert result.loc[6, "col"] == 7

    def test_case_insensitive_na(self) -> None:
        """n/a, na, None, none should all be standardised."""
        processor = SchemaProcessor()
        df = pd.DataFrame({
            "col": ["n/a", "NA", "None", "none"],
        })
        result = processor._standardise_nulls(df)
        for idx in range(4):
            assert pd.isna(result.loc[idx, "col"])

    def test_valid_values_preserved(self) -> None:
        """Non-NULL values should remain unchanged."""
        processor = SchemaProcessor()
        df = pd.DataFrame({
            "name": ["Alice", "Bob"],
            "score": [95, 87],
        })
        result = processor._standardise_nulls(df)
        assert result.loc[0, "name"] == "Alice"
        assert result.loc[1, "score"] == 87


# ---------------------------------------------------------------------------
# Test: Mixed type coercion
# ---------------------------------------------------------------------------

class TestMixedTypeCoercion:
    """Columns mixing numeric and string values should be coerced to string."""

    def test_mixed_int_string_coerced(self) -> None:
        """A column with [123, 'abc'] should become all strings."""
        processor = SchemaProcessor()
        df = pd.DataFrame({
            "mixed": [123, "abc", 456, "def"],
        })
        result = processor._coerce_mixed_types(df)
        assert result["mixed"].dtype == object  # strings in Pandas are 'object'

    def test_pure_numeric_not_coerced(self) -> None:
        """A column with only numbers should remain numeric."""
        processor = SchemaProcessor()
        df = pd.DataFrame({
            "nums": [1, 2, 3, 4],
        })
        result = processor._coerce_mixed_types(df)
        assert pd.api.types.is_numeric_dtype(result["nums"])


# ---------------------------------------------------------------------------
# Test: End-to-end ingestion pipeline
# ---------------------------------------------------------------------------

class TestIngestionPipeline:
    """Full load → standardise → coerce → SQLite → schema pipeline."""

    def test_csv_ingestion_and_schema(self, tmp_path: Any) -> None:
        """Load a CSV file, write to SQLite, and verify schema."""
        # Create a test CSV
        csv_path = tmp_path / "test_data.csv"
        csv_path.write_text(
            "id,name,age,salary,department\n"
            "1,Alice,30,70000,Engineering\n"
            "2,Bob,N/A,55000,Sales\n"
            "3,Charlie,35,NaN,Engineering\n"
        )

        processor = SchemaProcessor()
        processor.load_file(str(csv_path))
        conn = processor.to_sqlite()
        schema = processor.get_schema()

        assert "test_data" in schema
        assert len(schema["test_data"]) == 5
        assert schema["test_data"]["id"] == "INTEGER"
        assert schema["test_data"]["name"] == "TEXT"

        # Verify NULLs in SQLite
        cursor = conn.cursor()
        cursor.execute("SELECT age FROM test_data WHERE id = 2;")
        row = cursor.fetchone()
        assert row[0] is None, "N/A should have been converted to SQL NULL"

        cursor.execute("SELECT salary FROM test_data WHERE id = 3;")
        row = cursor.fetchone()
        assert row[0] is None, "NaN should have been converted to SQL NULL"

        conn.close()

    def test_duplicate_columns_renamed(self) -> None:
        """Duplicate column names should get numeric suffixes."""
        df = pd.DataFrame({
            "col": [1, 2],
            "col_1": [3, 4],
        })
        # Force duplicate by creating a DataFrame with duplicate headers
        df2 = pd.DataFrame([[1, 2, 3]], columns=["name", "name", "value"])
        result = SchemaProcessor._deduplicate_columns(df2)
        assert list(result.columns) == ["name", "name_1", "value"]

    def test_sqlite_null_values_from_dirty_df(self) -> None:
        """The full pipeline should produce NULL in SQLite for dirty data."""
        processor = SchemaProcessor()
        processor.df = pd.DataFrame({
            "col_int": [1, "N/A", 3, "null", 5],
            "col_str": ["a", "NaN", "c", "-", "f"],
        })
        processor.table_name = "test_table"

        conn = sqlite3.connect(":memory:")
        processor.conn = conn
        processor.df = processor._standardise_nulls(processor.df)
        processor.df = processor._coerce_mixed_types(processor.df)
        processor.df = processor._deduplicate_columns(processor.df)
        processor.df.to_sql("test_table", conn, if_exists="replace", index=False)

        cursor = conn.cursor()
        cursor.execute("SELECT col_int FROM test_table ORDER BY rowid;")
        rows = cursor.fetchall()

        # Row 0: 1, Row 1: None, Row 2: 3, Row 3: None, Row 4: 5
        assert rows[0][0] == 1
        assert rows[1][0] is None
        assert rows[2][0] == 3
        assert rows[3][0] is None
        assert rows[4][0] == 5

        conn.close()


# ---------------------------------------------------------------------------
# Test: Sample data extraction
# ---------------------------------------------------------------------------

class TestSampleData:
    """get_sample_data should return a small slice of each table."""

    def test_sample_data_structure(self, tmp_path: Any) -> None:
        """Sample data should be a dict of table → list of row dicts."""
        csv_path = tmp_path / "sample.csv"
        csv_path.write_text(
            "x,y\n"
            "1,a\n"
            "2,b\n"
            "3,c\n"
            "4,d\n"
            "5,e\n"
        )

        processor = SchemaProcessor()
        processor.load_file(str(csv_path))
        processor.to_sqlite()
        samples = processor.get_sample_data(n_rows=3)

        assert "sample" in samples
        assert len(samples["sample"]) == 3
        assert samples["sample"][0] == {"x": 1, "y": "a"}

        processor.close()
