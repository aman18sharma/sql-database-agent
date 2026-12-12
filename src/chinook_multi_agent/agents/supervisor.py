"""Supervisor agent: classifies user intent and delegates to a specialist agent."""

from __future__ import annotations

import json
import re

from langchain_core.messages import HumanMessage, SystemMessage

from chinook_multi_agent.agents.state import MultiAgentState, RouteName
from chinook_multi_agent.config import build_llm

SUPERVISOR_SYSTEM_PROMPT = """You are the Supervisor Router for the Chinook Music Store Multi-Agent System.
Classify the user's request into EXACTLY ONE specialist route:

- "schema": Questions about database structure, available tables, columns, primary/foreign keys, or "describe the database".
- "sql": Questions that require querying data, counting records, aggregations, rankings, revenue, customers, tracks, albums, artists, invoices, or playlists in the Chinook SQLite database.
- "docs": Questions about store policies, refunds, support hours, loyalty/VIP tiers, or the catalog guide stored in local markdown documents.
- "general": Greetings or general questions unrelated to the database or store documents.

Respond ONLY with compact JSON:
{"route": "schema" | "sql" | "docs" | "general", "reason": "one short sentence"}
"""


def _heuristic_route(question: str) -> RouteName | None:
    q = question.lower()
    if any(k in q for k in ("refund", "policy", "policies", "support hours", "loyalty", "vip", "platinum tier", "collector tier")):
        return "docs"
    if any(k in q for k in ("list tables", "describe the database", "what tables", "schema", "database structure")):
        return "schema"
    return None


def supervisor_node(state: MultiAgentState) -> dict:
    """Route the incoming question to schema, sql, docs, or general."""
    question = state["question"]
    trace = list(state.get("trace") or [])

    heuristic = _heuristic_route(question)
    if heuristic is not None:
        reason = f"Matched {heuristic} keywords directly."
        trace.append(f"supervisor -> {heuristic} ({reason})")
        return {"route": heuristic, "route_reason": reason, "trace": trace}

    llm = build_llm(provider=state.get("provider"), temperature=0.0)
    response = llm.invoke(
        [
            SystemMessage(content=SUPERVISOR_SYSTEM_PROMPT),
            HumanMessage(content=question),
        ]
    )
    raw = str(response.content).strip()

    route: RouteName = "sql"
    reason = "Defaulted to SQL specialist."
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            candidate = str(parsed.get("route", "sql")).lower().strip()
            if candidate in ("schema", "sql", "docs", "general"):
                route = candidate  # type: ignore[assignment]
            reason = str(parsed.get("reason", reason))
        except json.JSONDecodeError:
            pass

    trace.append(f"supervisor -> {route} ({reason})")
    return {"route": route, "route_reason": reason, "trace": trace}
