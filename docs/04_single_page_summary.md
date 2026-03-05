# HR AI Orchestration System — One Page Summary

**SampleTest Softwarehouse** | Voice-driven HR assistant powered by multi-agent AI orchestration

---

## What It Does

A user speaks into a browser. AI agents collaborate to complete the task. The user hears a response. No forms, no menus, no manual steps.

Three capabilities: generate offer letter PDFs, run workforce analytics, answer HR policy questions.

---

## How Orchestration Works

Rather than one overloaded agent, the system uses a **supervisor + three specialists** model. The supervisor classifies the request and hands it to the right agent. Each agent does one job.

```
Voice Input  →  Supervisor  →  Offer Agent    →  PDF generated
                            →  Analytics Agent →  SQL run + report written  →  Voice Response
                            →  Doc Q&A Agent   →  Document answered
```

The pipeline is built with **LangGraph** — a directed graph where nodes are agents, edges define execution order, and a shared typed state dict carries data between them. One input (`user_message`), one output (`voice_response`), structured fields in between.

---

## Request Lifecycle

1. User speaks → Deepgram transcribes → OpenAI LLM calls `handle_advanced_request`
2. LangGraph pipeline starts — supervisor classifies with `gpt-4o-mini` (JSON mode, temp=0)
3. Conditional edge routes to the matching agent node
4. Agent runs, writes result to `state["voice_response"]`
5. Response returned → OpenAI TTS speaks it back to the user

---

## Stack at a Glance

| Layer | Technology |
|---|---|
| Voice transport | LiveKit WebRTC |
| Speech-to-text | Deepgram nova-2 |
| Orchestration | LangGraph |
| LLM | OpenAI gpt-4.1-mini / gpt-4o-mini |
| Text-to-speech | OpenAI TTS (shimmer) |
| Database | PostgreSQL + SQLAlchemy |
| PDF generation | fpdf2 |
| Dashboard | Streamlit |

---