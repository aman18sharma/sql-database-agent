"""Guarded SQL specialist nodes: write_sql -> check_query -> run_query.

Implements all P11 requirements:
- Loads Chinook schema automatically
- Generates SQLite SELECT/WITH queries via LLM
- Blocks INSERT / UPDATE / DELETE / DROP and multi-statement SQL
- Loops back to write_sql on guardrail or sqlite3 errors (up to max_retries = 3)
- Triggers LangGraph human-in-the-loop interrupt() whenever row_count > 1,000
"""

from __future__ import annotations

import sqlite3

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import interrupt

from chinook_multi_agent.agents.state import (
    DEFAULT_MAX_RETRIES,
    ROW_APPROVAL_THRESHOLD,
    MultiAgentState,
)
from chinook_multi_agent.config import build_llm, get_settings
from chinook_multi_agent.db import (
    clean_sql_output,
    execute_readonly_query,
    get_schema,
    list_tables,
    validate_readonly_sql,
)

SQL_WRITER_SYSTEM_PROMPT = """You are an expert SQLite SQL generator for the Chinook digital music store database.
Rules:
1. Return ONLY a single valid SQLite SELECT (or WITH ... SELECT) query. No explanations, no markdown.
2. NEVER generate INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, or PRAGMA statements.
3. Use exact table and column names from the provided schema.
4. Use explicit aliases for aggregated columns so results are clear.
"""


def write_sql_node(state: MultiAgentState) -> dict:
    """Generate or repair a SQLite query based on the schema and any prior error."""
    settings = get_settings()
    db_path = settings.resolved_db_path
    trace = list(state.get("trace") or [])

    schema = state.get("schema")
    tables = state.get("tables")
    if not schema:
        tables = list_tables(db_path)
        schema = get_schema(db_path, tables)

    attempts = int(state.get("attempts") or 0) + 1
    prior_sql = state.get("sql_query")
    prior_error = state.get("error")

    user_prompt = f"Database Schema:\n{schema}\n\nQuestion: {state['question']}"
    if prior_error and prior_sql:
        user_prompt += (
            f"\n\nPrevious SQL attempt failed:\n{prior_sql}\n"
            f"Error message: {prior_error}\n"
            "Fix the SQL query and return ONLY the corrected SQLite SELECT query."
        )

    llm = build_llm(provider=state.get("provider"), temperature=0.0)
    response = llm.invoke(
        [
            SystemMessage(content=SQL_WRITER_SYSTEM_PROMPT),
            HumanMessage(content=user_prompt),
        ]
    )
    sql_query = clean_sql_output(str(response.content))
    trace.append(f"write_sql (attempt {attempts}) -> generated SQL")

    return {
        "tables": tables,
        "schema": schema,
        "sql_query": sql_query,
        "attempts": attempts,
        "max_retries": int(state.get("max_retries") or settings.max_sql_retries or DEFAULT_MAX_RETRIES),
        "error": None,
        "trace": trace,
    }


def check_query_node(state: MultiAgentState) -> dict:
    """Enforce read-only SQL guardrails before execution."""
    trace = list(state.get("trace") or [])
    sql_query = state.get("sql_query", "")

    is_valid, err = validate_readonly_sql(sql_query)
    if not is_valid:
        trace.append(f"check_query -> BLOCKED ({err})")
        return {"error": err, "trace": trace}

    trace.append("check_query -> PASSED")
    return {"error": None, "trace": trace}


def run_query_node(state: MultiAgentState) -> dict:
    """Execute the validated SQL query in read-only mode, with HITL approval for >1,000 rows."""
    settings = get_settings()
    threshold = settings.row_approval_threshold or ROW_APPROVAL_THRESHOLD
    trace = list(state.get("trace") or [])
    sql_query = state.get("sql_query", "")

    try:
        result = execute_readonly_query(settings.resolved_db_path, sql_query)
    except (sqlite3.Error, ValueError, FileNotFoundError) as exc:
        err_msg = f"SQLite execution error: {exc}"
        trace.append(f"run_query -> ERROR ({err_msg})")
        return {"error": err_msg, "trace": trace}

    if result.row_count > threshold:
        decision = interrupt(
            {
                "type": "row_limit_approval",
                "message": (
                    f"Query returns {result.row_count:,} rows, which exceeds the "
                    f"{threshold:,}-row approval threshold. Approve displaying full results?"
                ),
                "sql_query": sql_query,
                "row_count": result.row_count,
                "threshold": threshold,
                "preview": result.rows[:5],
            }
        )
        approved = bool(decision.get("approved")) if isinstance(decision, dict) else bool(decision)
        if not approved:
            trace.append(f"run_query -> REJECTED by human ({result.row_count} rows)")
            return {
                "columns": result.columns,
                "query_result": [],
                "row_count": result.row_count,
                "approval_status": "rejected",
                "error": None,
                "trace": trace,
            }

        trace.append(f"run_query -> APPROVED by human ({result.row_count} rows)")
        return {
            "columns": result.columns,
            "query_result": result.rows,
            "row_count": result.row_count,
            "approval_status": "approved",
            "error": None,
            "trace": trace,
        }

    trace.append(f"run_query -> OK ({result.row_count} rows)")
    return {
        "columns": result.columns,
        "query_result": result.rows,
        "row_count": result.row_count,
        "approval_status": "not_required",
        "error": None,
        "trace": trace,
    }
