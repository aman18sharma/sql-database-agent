"""Read-only SQLite helpers and SQL guardrails for the Chinook database.

Preserves and extends the P11 guardrails:
- list_tables & get_schema tools
- Comment stripping (-- and /* ... */)
- Blocks INSERT / UPDATE / DELETE / DROP (plus ALTER / CREATE / PRAGMA / ATTACH / REPLACE / VACUUM)
- Enforces single-statement SELECT or WITH queries
- Opens SQLite strictly in read-only URI mode (?mode=ro)
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|VACUUM)\b",
    re.IGNORECASE,
)


@dataclass
class QueryExecutionResult:
    """Structured result returned by read-only SQLite execution."""

    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int


def strip_sql_comments(sql: str) -> str:
    """Remove single-line (--) and block (/* ... */) SQL comments."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--[^\n]*", " ", no_block)
    return no_line.strip()


def clean_sql_output(raw_text: str) -> str:
    """Strip markdown code fences and surrounding whitespace from LLM SQL output."""
    text = raw_text.strip()
    fence_match = re.search(r"```(?:sql)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        text = fence_match.group(1).strip()
    return text.strip()


def validate_readonly_sql(sql: str) -> tuple[bool, str | None]:
    """Validate that a SQL query is a safe, single-statement read-only query.

    Returns:
        (True, None) if valid, otherwise (False, error_message).
    """
    cleaned = strip_sql_comments(sql)
    if not cleaned:
        return False, "SQL query is empty."

    # Disallow stacked statements (multiple statements separated by ';')
    without_trailing_semicolon = cleaned.rstrip().rstrip(";").strip()
    if ";" in without_trailing_semicolon:
        return False, "Multiple SQL statements are not allowed. Provide a single SELECT query."

    forbidden = FORBIDDEN_SQL_PATTERN.search(without_trailing_semicolon)
    if forbidden:
        keyword = forbidden.group(1).upper()
        return (
            False,
            f"Blocked mutating or DDL statement: '{keyword}' is not allowed. Read-only SELECT queries only.",
        )

    if not re.match(r"^(SELECT|WITH)\b", without_trailing_semicolon, flags=re.IGNORECASE):
        return False, "Only read-only queries starting with SELECT or WITH are permitted."

    return True, None


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(
            f"SQLite database not found at '{db_path}'. "
            "Run `uv run python scripts/download_chinook.py` or set CHINOOK_DB_PATH in .env."
        )
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def list_tables(db_path: Path) -> list[str]:
    """Return sorted user table names in the SQLite database."""
    with _connect_readonly(db_path) as conn:
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        )
        return [row["name"] for row in cursor.fetchall()]


def get_schema(db_path: Path, tables: list[str] | None = None) -> str:
    """Return CREATE TABLE DDL statements for all or selected tables."""
    available = list_tables(db_path)
    target_tables = available if not tables else [t for t in tables if t in available]

    if not target_tables:
        return "No matching tables found."

    placeholders = ",".join("?" for _ in target_tables)
    query = (
        f"SELECT name, sql FROM sqlite_master "
        f"WHERE type='table' AND name IN ({placeholders}) ORDER BY name;"
    )
    with _connect_readonly(db_path) as conn:
        rows = conn.execute(query, target_tables).fetchall()

    return "\n\n".join(f"-- Table: {row['name']}\n{row['sql']};" for row in rows if row["sql"])


def execute_readonly_query(db_path: Path, sql: str) -> QueryExecutionResult:
    """Execute a validated read-only SQL query and return columns, rows, and row_count."""
    is_valid, err = validate_readonly_sql(sql)
    if not is_valid:
        raise ValueError(err)

    with _connect_readonly(db_path) as conn:
        cursor = conn.execute(sql)
        columns = [desc[0] for desc in (cursor.description or [])]
        fetched = cursor.fetchall()
        rows = [dict(zip(columns, row)) for row in fetched]
        return QueryExecutionResult(columns=columns, rows=rows, row_count=len(rows))
