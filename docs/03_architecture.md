# Folder Structure & Architecture Design

## Folder Structure

```
HR_PROJECT/
│
├── agent.py                          # Voice agent worker (Entry Point 1)
├── main.py                           # Streamlit dashboard UI (Entry Point 2)
├── requirements.txt
├── .env                              # API keys and DB credentials (never committed)
│
├── src/
│   ├── prompt/
│   │   └── instructions.py           # System prompt injected into the voice LLM
│   │
│   ├── database/
│   │   ├── config.py                 # Reads DB_* env vars, assembles DATABASE_URL
│   │   ├── database.py               # SQLAlchemy engine + SessionLocal
│   │   └── models.py                 # EmployeeData ORM model
│   │
│   ├── utils/
│   │   └── employee_crud_operations.py  # Pure DB functions: onboard, search, update, delete
│   │
│   ├── context/
│   │   └── hr_context.txt            # Company knowledge base for Doc Q&A agent
│   │
│   └── orchestra/                    # Orchestration pipeline (LangGraph)
│       ├── state.py                  # OrchestraState TypedDict — shared pipeline memory
│       ├── graph.py                  # Graph definition + compile → advanced_graph
│       ├── logger.py                 # Colored logger → logs/orchestra.log
│       └── nodes/
│           ├── supervisor.py         # Classifier node: routes to the right agent
│           ├── offer_agent.py        # Offer letter generation + PDF rendering
│           ├── analysis_agent.py     # SQL generation + execution + report writing
│           └── doc_qa_agent.py       # HR document Q&A with session memory
│
├── outputs/                          # All runtime-generated files (never committed)
│   ├── state.json                    # IPC bridge between agent.py and main.py
│   ├── offer_letters/                # Generated PDF offer letters
│   └── analytics/
│       └── latest.json              # Most recent analytics result
│
├── logs/                             # Runtime logs (never committed)
│   ├── agent.log                     # LiveKit agent lifecycle + tool call logs
│   └── orchestra.log                 # Per-node orchestration pipeline logs
│
└── docs/                             # Project documentation
    ├── 01_problem_definition.md
    ├── 02_research.md
    └── 03_architecture.md            ← this file
```

---

## Architecture Overview

The system has two independent processes that share data through the filesystem.

```mermaid
flowchart TD
    subgraph process1 [Process 1 — agent.py]
        VoiceAgent["HRAssistant\nLiveKit Agent"]
        CRUD["CRUD Tools\nonboard / search / update / delete"]
        Pipeline["LangGraph Pipeline\nadvanced_graph"]
    end

    subgraph process2 [Process 2 — main.py]
        StreamlitUI["Streamlit Dashboard\n5 pages"]
    end

    subgraph infra [Infrastructure]
        LiveKitServer["LiveKit Server\nWebRTC + room management"]
        PostgreSQL["PostgreSQL\nemployee_data"]
        StateJSON["outputs/state.json\nIPC bridge"]
    end

    Browser["Browser"] -->|WebRTC audio| LiveKitServer
    LiveKitServer --> VoiceAgent
    VoiceAgent --> CRUD
    CRUD --> PostgreSQL
    VoiceAgent --> Pipeline
    Pipeline -->|writes| StateJSON
    Pipeline --> PostgreSQL
    StreamlitUI -->|reads| StateJSON
    StreamlitUI -->|reads| PostgreSQL
    StreamlitUI -->|dispatches job| LiveKitServer
    StreamlitUI -->|WebRTC iframe| Browser
```

---

## Orchestration Pipeline Design

The pipeline is a LangGraph `StateGraph` with one entry node (supervisor) and three terminal nodes (one per task type). All nodes share a single typed state object.

```mermaid
flowchart LR
    START --> supervisor_node

    supervisor_node -->|"offer_letter"| offer_agent_node
    supervisor_node -->|"analytics"| analysis_agent_node
    supervisor_node -->|"document_qa"| doc_qa_agent_node

    offer_agent_node --> END_NODE[END]
    analysis_agent_node --> END_NODE
    doc_qa_agent_node --> END_NODE
```

### Node Responsibilities

| Node | File | Single Responsibility |
|---|---|---|
| `supervisor` | `nodes/supervisor.py` | Classify the request + extract structured fields into state |
| `offer_agent` | `nodes/offer_agent.py` | Generate offer letter body via LLM + render A4 PDF via fpdf2 |
| `analytics` | `nodes/analysis_agent.py` | Generate SQL via LLM → execute → generate report via LLM |
| `doc_qa` | `nodes/doc_qa_agent.py` | Answer HR policy questions from a document, with session memory |

### Shared State

```
OrchestraState (TypedDict)
│
├── user_message        ← set before graph starts (the only input)
├── route               ← set by supervisor
├── voice_response      ← set by whichever terminal node runs (the only output)
│
├── offer_firstname / lastname / designation / salary / start_date  ← supervisor → offer_agent
├── offer_letter_body / offer_pdf_path                               ← offer_agent output
│
├── analytics_query                       ← supervisor → analytics
├── analytics_sql / rows / report         ← analytics output
│
├── doc_query                             ← supervisor → doc_qa
└── doc_answer                            ← doc_qa output
```

Data flows in one direction only: `supervisor` writes fields that downstream nodes consume. Terminal nodes write `voice_response` which is extracted after `END`.

---

## Module Separation Rationale

| Concern | Lives in | Reason for separation |
|---|---|---|
| Voice transport | `agent.py` | LiveKit-specific; isolated so swapping transport doesn't affect orchestration |
| Orchestration | `src/orchestra/` | Fully independent of voice layer; testable without LiveKit |
| Database access | `src/database/` + `src/utils/` | Single place for all SQL; no DB code scattered across nodes |
| HR knowledge | `src/context/hr_context.txt` | Plain text file; update company info without touching code |
| Agent instructions | `src/prompt/instructions.py` | Prompt changes don't require touching agent logic |
| UI | `main.py` | Separate process; reads outputs, never calls agent code directly |
| Generated outputs | `outputs/` | All runtime artifacts in one place; easy to `.gitignore` |
| Logs | `logs/` | Separate from source; easy to `.gitignore` and tail independently |

---


## Logging Architecture

Two separate logs serve different purposes:

```
logs/
├── agent.log        Written by Python logging in agent.py
│                    → LiveKit room events, tool call invocations, errors
│                    → Read by Streamlit via _read_log_from_offset() (new lines only)
│
└── orchestra.log    Written by src/orchestra/logger.py
                     → One line per node event, with node name and timestamp
                     → Color-coded in terminal (cyan/green/yellow/magenta per node)
                     → Auto-refreshed in Streamlit Voice page every 2 seconds
```

Example orchestra log sequence for an offer letter request:
```
[14:30:00] [SUPERVISOR  ] Received: "Generate an offer letter for Ali Hassan..."
[14:30:01] [SUPERVISOR  ] Route → OFFER_LETTER  (0.94s)
[14:30:01] [OFFER_AGENT ] LLM call: generating offer letter body
[14:30:04] [OFFER_AGENT ] Letter body generated (1842 chars, 2.8s)
[14:30:04] [OFFER_AGENT ] PDF saved → outputs/offer_letters/Ali_Hassan_20260303_143004.pdf  ✓
[14:30:04] [OFFER_AGENT ] outputs/state.json updated  ✓
```
