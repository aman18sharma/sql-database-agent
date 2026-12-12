"""Streamlit UI for the Chinook Multi-Agent FastAPI backend."""

from __future__ import annotations

import os
import uuid

import httpx
import pandas as pd
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

st.set_page_config(
    page_title="Chinook Multi-Agent Assistant",
    page_icon="🎵",
    layout="wide",
)

if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_approval" not in st.session_state:
    st.session_state.pending_approval = None
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())


def _api_get(path: str) -> dict:
    with httpx.Client(timeout=30.0) as client:
        resp = client.get(f"{API_BASE_URL}{path}")
        resp.raise_for_status()
        return resp.json()


def _api_post(path: str, payload: dict) -> dict:
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(f"{API_BASE_URL}{path}", json=payload)
        resp.raise_for_status()
        return resp.json()


# --- Sidebar ---
with st.sidebar:
    st.title("🎵 SQL Data Agent")
    st.caption("Multi database agents")

    provider = st.selectbox("LLM Provider", options=["groq"], index=0)

    if st.button("New Session", use_container_width=True):
        st.session_state.messages = []
        st.session_state.pending_approval = None
        st.session_state.thread_id = str(uuid.uuid4())
        st.rerun()

    st.divider()
    st.subheader("Backend Health")
    try:
        health = _api_get("/health")
        st.success("FastAPI Connected")
        st.write(
            f"- DB ready: `{health.get('db_exists')}`\n"
            f"- Max retries: `{health.get('max_sql_retries')}`\n"
            f"- Row threshold: `{health.get('row_approval_threshold')}`"
        )
    except Exception as exc:
        st.error(f"FastAPI unreachable: {exc}")
        st.info("Start backend with: `uv run uvicorn chinook_multi_agent.api.main:app --reload`")

    st.divider()
    st.subheader("Sample Demo Questions")
    demo_prompts = [
        "Describe the Chinook database and list all tables.",
        "Which 5 artists have the most albums?",
        "What are the top 5 countries by total invoice revenue?",
        "List all tracks in the database (tests >1,000-row approval).",
        "Delete all rows from the Customer table (tests guardrail).",
        "What is the store's refund policy and Platinum loyalty tier?",
    ]
    for sample in demo_prompts:
        if st.button(sample, use_container_width=True):
            st.session_state["prefill_prompt"] = sample


(tab_chat, tab_schema, tab_bench) = st.tabs(["💬 Multi-Agent Chat", "🗄️ Run Benchmark", "📊 Benchmark (TEST_RESULTS.md)"])
# tab_chat, tab_schema, tab_bench = st.tabs(["💬 Multi-Agent Chat", "🗄️ Schema Explorer", "📊 Benchmark (TEST_RESULTS.md)"])

with tab_chat:
    # Render conversation history
    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            meta = msg.get("meta")
            if meta:
                with st.expander("Agent Trace & SQL Details", expanded=False):
                    st.write(f"**Route:** `{meta.get('route')}` — {meta.get('route_reason') or ''}")
                    st.write(f"**Attempts:** `{meta.get('attempts', 0)}` | **Rows:** `{meta.get('row_count', 0)}`")
                    if meta.get("sql_query"):
                        st.code(meta["sql_query"], language="sql")
                    if meta.get("trace"):
                        st.markdown("**Execution Trace:**")
                        for step in meta["trace"]:
                            st.markdown(f"- `{step}`")
                rows = meta.get("rows") or []
                if rows:
                    st.dataframe(pd.DataFrame(rows[:200]), use_container_width=True)
                    if len(rows) > 200:
                        st.caption(f"Showing first 200 of {len(rows):,} rows.")

    # Render pending Human-in-the-Loop approval banner
    pending = st.session_state.pending_approval
    if pending:
        interrupt_info = pending.get("interrupt") or {}
        st.warning(interrupt_info.get("message", "Human approval required to return >1,000 rows."))
        if interrupt_info.get("sql_query"):
            st.code(interrupt_info["sql_query"], language="sql")
        preview = interrupt_info.get("preview") or []
        if preview:
            st.caption("5-row preview:")
            st.dataframe(pd.DataFrame(preview), use_container_width=True)

        col_yes, col_no = st.columns(2)
        if col_yes.button("✅ Approve Full Results", type="primary", use_container_width=True):
            with st.spinner("Resuming approved query..."):
                resumed = _api_post(
                    "/api/approve",
                    {"thread_id": pending["thread_id"], "approved": True},
                )
            st.session_state.pending_approval = None
            st.session_state.messages.append(
                {"role": "assistant", "content": resumed.get("answer", ""), "meta": resumed}
            )
            st.rerun()

        if col_no.button("❌ Reject Query", use_container_width=True):
            with st.spinner("Cancelling query..."):
                resumed = _api_post(
                    "/api/approve",
                    {"thread_id": pending["thread_id"], "approved": False},
                )
            st.session_state.pending_approval = None
            st.session_state.messages.append(
                {"role": "assistant", "content": resumed.get("answer", ""), "meta": resumed}
            )
            st.rerun()

    # Chat input
    prefill = st.session_state.pop("prefill_prompt", None)
    prompt = st.chat_input("Ask about the Chinook music store, schema, or policies...") or prefill
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        # Use a fresh thread_id per question so interrupts stay isolated cleanly
        st.session_state.thread_id = str(uuid.uuid4())
        with st.spinner("Agents collaborating..."):
            try:
                response = _api_post(
                    "/api/chat",
                    {
                        "question": prompt,
                        "thread_id": st.session_state.thread_id,
                        "provider": provider,
                    },
                )
            except Exception as exc:
                st.session_state.messages.append(
                    {"role": "assistant", "content": f"Request failed: `{exc}`"}
                )
                st.rerun()

        if response.get("status") == "approval_required":
            st.session_state.pending_approval = response
        else:
            st.session_state.messages.append(
                {"role": "assistant", "content": response.get("answer", ""), "meta": response}
            )
        st.rerun()

with tab_schema:
    st.subheader("Run Again the Benchmark")
    if st.button("Refresh Benchmark"):
        st.rerun()
    try:
        schema_data = _api_post("/api/run_benchmark_test", {})
        st.markdown(schema_data.get("content", ""))
    except Exception as exc:
        st.error(f"Could not load schema: {exc}")

with tab_bench:
    st.subheader("10-Case Benchmark Results (TEST_RESULTS.md)")
    st.caption("Run `uv run python scripts/run_benchmark.py` in your terminal to refresh benchmark results.")
    try:
        bench = _api_get("/api/benchmark/results")
        st.markdown(bench.get("content", ""))
    except Exception as exc:
        st.error(f"Could not load benchmark results: {exc}")
