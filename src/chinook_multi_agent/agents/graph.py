"""Compiled LangGraph multi-agent workflow and thread-aware service wrapper."""

from __future__ import annotations

import uuid
from functools import lru_cache
from typing import Any, Literal

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from chinook_multi_agent.agents.analyst_agent import analyst_node
from chinook_multi_agent.agents.docs_agent import docs_search_node
from chinook_multi_agent.agents.schema_agent import schema_explorer_node
from chinook_multi_agent.agents.sql_agent import (
    check_query_node,
    run_query_node,
    write_sql_node,
)
from chinook_multi_agent.agents.state import DEFAULT_MAX_RETRIES, MultiAgentState
from chinook_multi_agent.agents.supervisor import supervisor_node
from chinook_multi_agent.config import get_settings


def _route_from_supervisor(state: MultiAgentState) -> str:
    route = state.get("route", "general")
    if route == "schema":
        return "schema_explorer"
    if route == "sql":
        return "write_sql"
    if route == "docs":
        return "docs_search"
    return "analyst"


def _route_after_check(state: MultiAgentState) -> str:
    if state.get("error"):
        attempts = int(state.get("attempts") or 0)
        max_retries = int(state.get("max_retries") or DEFAULT_MAX_RETRIES)
        if attempts < max_retries:
            return "write_sql"
        return "analyst"
    return "run_query"


def _route_after_run(state: MultiAgentState) -> str:
    if state.get("error"):
        attempts = int(state.get("attempts") or 0)
        max_retries = int(state.get("max_retries") or DEFAULT_MAX_RETRIES)
        if attempts < max_retries:
            return "write_sql"
    return "analyst"


def build_multi_agent_graph():
    """Construct and compile the multi-agent StateGraph with InMemorySaver."""
    builder = StateGraph(MultiAgentState)

    builder.add_node("supervisor", supervisor_node)
    builder.add_node("schema_explorer", schema_explorer_node)
    builder.add_node("docs_search", docs_search_node)
    builder.add_node("write_sql", write_sql_node)
    builder.add_node("check_query", check_query_node)
    builder.add_node("run_query", run_query_node)
    builder.add_node("analyst", analyst_node)

    builder.add_edge(START, "supervisor")
    builder.add_conditional_edges(
        "supervisor",
        _route_from_supervisor,
        {
            "schema_explorer": "schema_explorer",
            "write_sql": "write_sql",
            "docs_search": "docs_search",
            "analyst": "analyst",
        },
    )

    builder.add_edge("schema_explorer", "analyst")
    builder.add_edge("docs_search", "analyst")

    builder.add_edge("write_sql", "check_query")
    builder.add_conditional_edges(
        "check_query",
        _route_after_check,
        {"write_sql": "write_sql", "run_query": "run_query", "analyst": "analyst"},
    )
    builder.add_conditional_edges(
        "run_query",
        _route_after_run,
        {"write_sql": "write_sql", "analyst": "analyst"},
    )
    builder.add_edge("analyst", END)

    return builder.compile(checkpointer=InMemorySaver())


class MultiAgentService:
    """Thread-aware runner that cleanly surfaces LangGraph HITL interrupts."""

    def __init__(self) -> None:
        self.graph = build_multi_agent_graph()

    def _format_output(self, thread_id: str, result: dict[str, Any]) -> dict[str, Any]:
        interrupts = result.get("__interrupt__")
        if interrupts:
            first = interrupts[0]
            payload = getattr(first, "value", first)
            return {
                "thread_id": thread_id,
                "status": "approval_required",
                "route": result.get("route"),
                "route_reason": result.get("route_reason"),
                "sql_query": result.get("sql_query"),
                "attempts": int(result.get("attempts") or 0),
                "trace": result.get("trace", []),
                "interrupt": payload,
            }

        return {
            "thread_id": thread_id,
            "status": "completed",
            "route": result.get("route"),
            "route_reason": result.get("route_reason"),
            "sql_query": result.get("sql_query"),
            "columns": result.get("columns", []),
            "rows": result.get("query_result", []),
            "row_count": int(result.get("row_count") or 0),
            "approval_status": result.get("approval_status"),
            "attempts": int(result.get("attempts") or 0),
            "error": result.get("error"),
            "answer": result.get("final_answer", ""),
            "trace": result.get("trace", []),
        }

    def ask(
        self,
        question: str,
        thread_id: str | None = None,
        provider: Literal["groq", "google"] | None = None,
    ) -> dict[str, Any]:
        """Run a new question through the multi-agent graph."""
        settings = get_settings()
        tid = thread_id or str(uuid.uuid4())
        initial_state: MultiAgentState = {
            "question": question,
            "provider": provider or settings.llm_provider,
            "attempts": 0,
            "max_retries": settings.max_sql_retries,
            "error": None,
            "approval_status": "not_required",
            "trace": [],
            "query_result": [],
            "columns": [],
            "row_count": 0,
        }
        result = self.graph.invoke(initial_state, config={"configurable": {"thread_id": tid}})
        return self._format_output(tid, result)

    def resume_approval(self, thread_id: str, approved: bool) -> dict[str, Any]:
        """Resume an interrupted thread with human approval or rejection."""
        result = self.graph.invoke(
            Command(resume={"approved": approved}),
            config={"configurable": {"thread_id": thread_id}},
        )
        return self._format_output(thread_id, result)


@lru_cache(maxsize=1)
def get_agent_service() -> MultiAgentService:
    """Return a singleton MultiAgentService backed by InMemorySaver."""
    return MultiAgentService()
