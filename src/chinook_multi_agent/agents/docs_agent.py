"""Document Search specialist agent over the 3 local music store documents."""

from __future__ import annotations

import re
from pathlib import Path

from chinook_multi_agent.agents.state import MultiAgentState
from chinook_multi_agent.config import get_settings


def search_documents(query: str, docs_dir: Path, top_k: int = 3) -> list[dict[str, str]]:
    """Keyword-ranked search over local markdown documents in docs/."""
    if not docs_dir.exists():
        return []

    tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 2]
    scored: list[tuple[int, str, str]] = []

    for md_file in sorted(docs_dir.glob("*.md")):
        content = md_file.read_text(encoding="utf-8")
        lowered = content.lower()
        score = sum(lowered.count(tok) for tok in tokens) if tokens else 1
        scored.append((score, md_file.name, content.strip()))

    scored.sort(key=lambda item: item[0], reverse=True)
    results = [
        {"document": name, "score": str(score), "content": content}
        for score, name, content in scored[:top_k]
        if score > 0
    ]

    # Fallback: return all docs if no exact token matched so the analyst can still answer
    if not results:
        results = [
            {"document": name, "score": "0", "content": content}
            for _, name, content in scored[:top_k]
        ]
    return results


def docs_search_node(state: MultiAgentState) -> dict:
    """Search the 3 local music store policy/guide documents."""
    settings = get_settings()
    trace = list(state.get("trace") or [])
    snippets = search_documents(state["question"], settings.resolved_docs_dir)
    trace.append(f"docs_agent -> retrieved {len(snippets)} document(s)")
    return {"doc_snippets": snippets, "trace": trace}
