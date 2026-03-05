# Problem Definition & Analysis

## The Mission

Build a voice-first **AI Orchestration system** for HR operations at SampleTest Softwarehouse — where a user speaks naturally and multiple AI agents collaborate behind the scenes to complete complex tasks: generating formal documents, running data analytics, and answering policy questions.

The system must feel as effortless as talking to a person, while internally coordinating several specialized agents without the user ever seeing that complexity.

---

## The Core Problem

Traditional HR tools require navigating menus, filling forms, and switching between systems. The goal here is to replace all of that with a single voice interface backed by an intelligent orchestration layer.

Three specific HR problems needed to be solved:

| Problem | What the user needs |
|---|---|
| Document generation | "Generate an offer letter for David Smith as a Senior Developer at 150,000" |
| Workforce analytics | "How many employees do we have in engineering?" |
| Policy & information | "What is the leave policy at SampleTest?" |

Each of these is a fundamentally different task — one writes a file, one queries a database, one reads a knowledge base. A single agent cannot handle all three well. They need to be separated into specialized agents.

---

## Why Orchestration?

Without orchestration, you have two bad options:

- **One massive agent** — overloaded with instructions, unreliable, slow, and hard to debug
- **Three separate agents** — no coordination, the user must know which one to call

Orchestration solves this by adding a **supervisor layer** that sits between the user's voice and the specialized agents. The user speaks once. The supervisor decides which agent to activate. The right agent runs. The user hears a response.

```
User Voice
    ↓
Supervisor (classifies the request)
    ↓
┌──────────┬──────────────┬────────────┐
│ Offer    │  Analytics   │  Doc Q&A   │
│ Agent    │  Agent       │  Agent     │
└──────────┴──────────────┴────────────┘
    ↓
Voice Response back to user
```

---

## Requirements Analysis

### Input — Voice-first UX

The interface must feel like Super Whisper: the user speaks naturally, the system understands intent, no clicks or forms required. This means:
- Real-time speech-to-text with low latency
- Voice activity detection (knows when the user stops speaking)
- Text-to-speech response (the agent speaks back)
- A visual indicator showing whether the agent is listening or speaking

### Logs — Visible AI Processing

Every agent action must be traceable. When the orchestration pipeline runs, each step (classification, agent execution, LLM calls, file saves) must be logged with a timestamp and the name of the node that produced it. These logs must be readable in real time from the UI — not buried in a terminal.

### Structure — No Data Contamination

Different output types (PDFs, analytics results, Q&A history) must be stored separately and never mixed. Credentials must not be in source code. Each concern — voice, database, orchestration, UI — must live in its own module with clear boundaries.

---

## Constraints

- Correct integration between the UI (Streamlit) and Backend (Livekit + Langgraph)
- The LangGraph pipeline uses synchronous LLM calls; it must not block the async voice event loop
- The same request must not be processed twice if the LLM retries the tool call (voice interruption handling)

