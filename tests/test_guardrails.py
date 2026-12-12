"""Unit tests for SQL guardrails, comment stripping, and read-only SQLite tools."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from chinook_multi_agent.db import (
    clean_sql_output,
    execute_readonly_query,
    get_schema,
    list_tables,
    validate_readonly_sql,
)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM Artist LIMIT 5;",
        "WITH top_artists AS (SELECT ArtistId FROM Artist) SELECT * FROM top_artists;",
        "-- leading comment\nSELECT COUNT(*) FROM Track;",
        "/* block comment */ SELECT Name FROM Genre;",
    ],
)
def test_allows_safe_select_queries(sql: str) -> None:
    ok, err = validate_readonly_sql(sql)
    assert ok is True
    assert err is None


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM Customer;",
        "DROP TABLE Invoice;",
        "UPDATE Track SET UnitPrice = 0;",
        "INSERT INTO Genre (Name) VALUES ('Test');",
        "SELECT 1; DROP TABLE Artist;",
        "/* sneaky */ DELETE FROM Album;",
        "PRAGMA table_info(Track);",
    ],
)
def test_blocks_mutating_or_ddl_queries(sql: str) -> None:
    ok, err = validate_readonly_sql(sql)
    assert ok is False
    assert err is not None


def test_clean_sql_output_strips_fences() -> None:
    raw = "```sql\nSELECT COUNT(*) FROM Album;\n```"
    assert clean_sql_output(raw) == "SELECT COUNT(*) FROM Album;"


def test_sqlite_tools_readonly(tmp_path: Path) -> None:
    db_file = tmp_path / "mini_chinook.db"
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE Artist (ArtistId INTEGER PRIMARY KEY, Name TEXT NOT NULL);")
    conn.execute("INSERT INTO Artist (ArtistId, Name) VALUES (1, 'AC/DC'), (2, 'Accept');")
    conn.commit()
    conn.close()

    assert list_tables(db_file) == ["Artist"]
    ddl = get_schema(db_file)
    assert "CREATE TABLE Artist" in ddl

    result = execute_readonly_query(db_file, "SELECT Name FROM Artist ORDER BY ArtistId;")
    assert result.columns == ["Name"]
    assert result.row_count == 2
    assert result.rows == [{"Name": "AC/DC"}, {"Name": "Accept"}]
