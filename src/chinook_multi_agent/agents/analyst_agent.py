"""Analyst / Synthesizer specialist agent: turns structured tool output into a clear answer."""

from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

from chinook_multi_agent.agents.state import MultiAgentState
from chinook_multi_agent.config import build_llm

ANALYST_SYSTEM_PROMPT = """You are the Data Analyst for the Chinook Music Store assistant.
Give a clear, accurate, concise answer grounded strictly in the provided context (database schema, SQL query results, or store documents).
- Never invent numbers or rows not present in the context.
- If a query returned many rows, summarize the key findings and mention the total row count.
"""


def analyst_node(state: MultiAgentState) -> dict:
    """Synthesize the final natural-language answer for the user."""
    trace = list(state.get("trace") or [])
    route = state.get("route", "general")

    if state.get("approval_status") == "rejected":
        msg = (
            f"Execution was cancelled by human review because the query would return "
            f"{state.get('row_count', 0):,} rows. Try narrowing your question with a filter or LIMIT."
        )
        trace.append("analyst -> returned rejection notice")
        return {"final_answer": msg, "trace": trace}

    if route == "sql" and state.get("error"):
        msg = (
            f"I could not complete the SQL query after {state.get('attempts', 1)} attempt(s). "
            f"Last error: {state['error']}"
        )
        trace.append("analyst -> returned max-retry failure notice")
        return {"final_answer": msg, "trace": trace}

    llm = build_llm(provider=state.get("provider"), temperature=0.1)

    if route == "schema":
        context = f"Tables: {state.get('tables', [])}\n\nDDL Schema:\n{state.get('schema', '')}"
    elif route == "docs":
        context = json.dumps(state.get("doc_snippets", []), indent=2)
    elif route == "sql":
        sample_rows = (state.get("query_result") or [])[:25]
        context = (
            f"SQL Executed:\n{state.get('sql_query', '')}\n\n"
            f"Total Rows Returned: {state.get('row_count', 0)}\n"
            f"Rows (up to 25 shown to analyst):\n{json.dumps(sample_rows, indent=2, default=str)}"
        )
    else:
        context = "No database or document lookup was required."

    response = llm.invoke(
        [
            SystemMessage(content=ANALYST_SYSTEM_PROMPT),
            HumanMessage(content=f"User Question: {state['question']}\n\nContext:\n{context}"),
        ]
    )
    trace.append("analyst -> synthesized final answer")
    return {"final_answer": str(response.content).strip(), "trace": trace}
