# Research

## What is AI Orchestration?

AI orchestration is the practice of coordinating multiple AI agents or LLM calls through a defined pipeline, where each step has a specific role and passes structured data to the next. Rather than one LLM doing everything, each agent is given a narrow, well-defined job it can do reliably.

The key insight is **separation of concerns applied to AI**: a classifier agent should only classify, a document agent should only generate documents, an analytics agent should only run queries and interpret data.

---

## Technology Choices

### LangGraph — Pipeline Engine

LangGraph was chosen as the orchestration framework. It models the pipeline as a **directed graph** where:
- **Nodes** are Python functions (the agents)
- **Edges** define the execution order
- **Conditional edges** allow branching based on the result of a node
- **State** is a typed dictionary passed through every node

The alternative was LangChain's sequential chains, but LangGraph is better suited here because the routing decision (which agent to run) is dynamic — it depends on what the user said — making a static chain the wrong model.

```
START → supervisor → [conditional] → offer_agent / analytics / doc_qa → END
```

The entire pipeline is compiled once at startup (`advanced_graph = build_graph().compile()`) and reused for every request.

### LiveKit — Voice Transport

LiveKit provides the WebRTC infrastructure that carries audio between the browser and the agent worker. It handles room management, participant sessions, and media streaming. The agent worker registers under a named identity (`"sampletest-hr-agent"`), and the Streamlit UI dispatches a job to that worker when the user clicks "Start Voice".

This decoupled dispatch model means the voice agent and the UI are completely independent processes — the UI doesn't need to know how the agent works, and the agent doesn't need to know the UI exists.

### Deepgram — Speech-to-Text

Deepgram's `nova-2` model was selected for its low latency and accuracy on conversational speech. Silero VAD (Voice Activity Detection) runs locally to detect when the user starts and stops speaking, which prevents the LLM from being triggered by background noise or partial sentences.

### OpenAI — LLM and TTS

Two models are used at different points:

| Model | Where used | Why |
|---|---|---|
| `gpt-4o-mini` | Supervisor node | Classification only — fast, cheap, deterministic (temp=0) |
| `gpt-4.1-mini` | All three agent nodes | Generation tasks — letter writing, SQL, report writing, Q&A |

The supervisor uses `response_format={"type": "json_object"}` to guarantee structured JSON output, which is then parsed and written directly into the shared state. This eliminates the need for output parsers or prompt engineering for format compliance.

OpenAI TTS with voice `shimmer` at speed `1.1` was chosen for a professional, natural-sounding HR assistant voice.

### Streamlit — Dashboard UI

Streamlit was selected for rapid UI development. It provides the dashboard pages (database view, offer letters, analytics, query history) and hosts the WebRTC iframe. Its `@st.fragment(run_every=2)` decorator is used to auto-refresh the log panel every 2 seconds without rerunning the full page, which keeps the UI responsive while the agent is working.

---

## Key Design Decisions

### Supervisor Pattern

The supervisor is a **pure classifier** — it does no work other than reading the user's message and deciding which agent should handle it. This keeps it fast, cheap, and easy to test. If the supervisor makes a wrong decision, only the routing is wrong; no downstream work has been done yet.

The supervisor also acts as an **extractor**: it pulls structured fields (name, salary, designation, start date) out of the natural-language request and writes them into the shared state, so downstream agents receive clean typed data rather than raw text.

### Shared State as Single Source of Truth

All data flows through one `OrchestraState` TypedDict. Every node receives the full state, reads what it needs, and writes its outputs back. This means:
- Nodes are stateless functions — they don't hold data between calls
- The full execution context is always visible and inspectable
- Adding a new node requires only adding fields to the state definition


---

## Multi-turn Memory in Doc Q&A

The document Q&A agent maintains conversation history using a module-level `_session_messages` list. On the first question in a session, the full HR context document (`src/context/hr_context.txt`) is embedded in the conversation. On subsequent questions, only the new question is appended — the document is not resent. This approach:
- Saves tokens on follow-up questions
- Preserves context across multiple questions in one session
- Resets cleanly when a new LiveKit session begins
