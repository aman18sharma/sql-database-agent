"""Shared state schema for the Chinook Multi-Agent LangGraph workflow."""

from __future__ import annotations

from typing import Any, Literal, TypedDict

ROW_APPROVAL_THRESHOLD = 1000
DEFAULT_MAX_RETRIES = 3

RouteName = Literal["schema", "sql", "docs", "general"]


class MultiAgentState(TypedDict, total=False):
    """Unified state passed between supervisor and specialist agents."""

    # Input & routing
    question: str
    provider: Literal["groq", "google"]
    route: RouteName
    route_reason: str
    trace: list[str]

    # Schema specialist output
    tables: list[str]
    schema: str

    # Docs specialist output
    doc_snippets: list[dict[str, str]]

    # Guarded SQL specialist fields (aligned with P11 GuardedSQLState)
    sql_query: str
    columns: list[str]
    query_result: list[dict[str, Any]]
    row_count: int
    approval_status: Literal["not_required", "approved", "rejected"]
    error: str | None
    attempts: int
    max_retries: int

    # Final natural-language answer
    final_answer: str
