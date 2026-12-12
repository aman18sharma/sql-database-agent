"""Schema Explorer specialist agent using list_tables and get_schema tools."""

from __future__ import annotations

from chinook_multi_agent.agents.state import MultiAgentState
from chinook_multi_agent.config import get_settings
from chinook_multi_agent.db import get_schema, list_tables


def schema_explorer_node(state: MultiAgentState) -> dict:
    """Inspect Chinook tables and DDL schema."""
    settings = get_settings()
    db_path = settings.resolved_db_path
    trace = list(state.get("trace") or [])

    tables = list_tables(db_path)
    schema = get_schema(db_path, tables)

    trace.append(f"schema_agent -> loaded {len(tables)} tables")
    return {
        "tables": tables,
        "schema": schema,
        "trace": trace,
    }
