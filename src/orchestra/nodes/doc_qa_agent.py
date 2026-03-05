import json
import os
import time
from datetime import datetime
from pathlib import Path

from openai import OpenAI

from src.orchestra.state import OrchestraState
from src.orchestra import logger as orch_log

NODE = "DOC_QA      "

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_CONTEXT_FILE = _PROJECT_ROOT / "src" / "context" / "hr_context.txt"
_STATE_FILE   = _PROJECT_ROOT / "outputs" / "state.json"

_SYSTEM_PROMPT = (
    "You are a helpful HR assistant at SampleTest Softwarehouse. "
    "Answer the user's question using ONLY the information in the company document provided. "
    "If the answer is not in the document, say so honestly — do not make things up. "
    "Keep your answer concise, clear, and professional. "
    "Respond in 2-4 sentences suitable for text-to-speech — avoid lists, bullet points, or headers."
)

# Module-level session messages list.
# Cleared by reset_doc_session() at the start of each new LiveKit session.
# Accumulates turns within a session so the doc is only sent once.
_session_messages: list[dict] = []


def reset_doc_session() -> None:
    """Clear conversation history. Call once at the start of each new LiveKit session."""
    global _session_messages
    _session_messages = []
    orch_log.log(NODE, "Session reset — conversation history cleared")


def _read_context_file() -> str:
    if not _CONTEXT_FILE.exists():
        orch_log.log(NODE, f"Context file not found: {_CONTEXT_FILE}")
        return ""
    with open(_CONTEXT_FILE, "r", encoding="utf-8") as f:
        return f.read()


def _append_to_state_json(question: str, answer: str) -> None:
    """Append a Q&A pair to outputs/state.json under the user_queries key."""
    try:
        _STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        saved: dict = {}
        if _STATE_FILE.exists():
            try:
                with open(_STATE_FILE, "r", encoding="utf-8") as f:
                    saved = json.load(f)
            except Exception:
                saved = {}

        if "user_queries" not in saved or not isinstance(saved["user_queries"], list):
            saved["user_queries"] = []

        saved["user_queries"].append({
            "question": question,
            "answer":   answer,
            "created":  datetime.now().isoformat(),
        })

        with open(_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(saved, f, indent=2, ensure_ascii=False)

        orch_log.log(NODE, f"outputs/state.json updated ({len(saved['user_queries'])} query total)  ✓")
    except Exception as exc:
        orch_log.log(NODE, f"Warning: could not write to state.json — {exc}")


def doc_qa_agent_node(state: OrchestraState) -> OrchestraState:
    global _session_messages

    query = state.get("doc_query") or ""
    orch_log.log(NODE, f'Query: "{query}"')

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    # ── First query in session: read file and build full context ─────────────
    if not _session_messages:
        doc_text = _read_context_file()
        if not doc_text.strip():
            state["voice_response"] = (
                "I'm sorry, I couldn't load the company document to answer your question. "
                "Please check that src/context/hr_context.txt exists."
            )
            return state

        orch_log.log(NODE, "Turn 1 — building session context with full document")
        _session_messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"COMPANY DOCUMENT:\n{doc_text}\n\nQUESTION: {query}",
            },
        ]
    else:
        # ── Subsequent queries: reuse existing history, append new question ──
        turn = len([m for m in _session_messages if m["role"] == "user"])
        history_msgs = len(_session_messages)
        orch_log.log(
            NODE,
            f"Turn {turn + 1} — reusing session context "
            f"({history_msgs} messages in history, document not resent)",
        )
        _session_messages.append({"role": "user", "content": query})

    # ── LLM call ─────────────────────────────────────────────────────────────
    orch_log.log(NODE, "LLM call: answering from document context")
    t0 = time.time()

    resp = client.chat.completions.create(
        model=os.getenv("LLM_CHOICE", "gpt-4.1-mini"),
        messages=_session_messages,
        temperature=0.3,
    )
    answer = resp.choices[0].message.content.strip()

    _session_messages.append({"role": "assistant", "content": answer})
    orch_log.log(NODE, f"Answer generated ({len(answer)} chars, {time.time()-t0:.1f}s)  ✓")

    # ── Persist Q&A to state.json ─────────────────────────────────────────────
    _append_to_state_json(query, answer)

    state["doc_answer"]     = answer
    state["voice_response"] = answer
    return state
