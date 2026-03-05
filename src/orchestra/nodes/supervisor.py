import json
import os
import time
from openai import OpenAI
from src.orchestra.state import OrchestraState
from src.orchestra import logger as orch_log

NODE = "SUPERVISOR  "

_SYSTEM_PROMPT = """You are the orchestration supervisor for an HR voice assistant at SampleTest Softwarehouse.
Your job is to classify the user's request into exactly one of three categories and extract the relevant fields.

Categories:
- offer_letter  : User wants to generate a job/offer letter for a candidate
- analytics     : User wants statistics, counts, averages, or any data analysis on employees
- document_qa   : User has a question about company policies, benefits, leave, HR info, or general SampleTest Softwarehouse info

Return a JSON object with this exact structure (use null for fields that don't apply):
{
  "route": "offer_letter" | "analytics" | "document_qa",
  "offer_firstname":   "<string or null>",
  "offer_lastname":    "<string or null>",
  "offer_designation": "<string or null>",
  "offer_salary":      <number or null>,
  "offer_start_date":  "<YYYY-MM-DD or null>",
  "analytics_query":   "<verbatim user question or null>",
  "doc_query":         "<verbatim user question or null>"
}

Rules:
- offer_salary must be a plain number (no currency symbols)
- offer_start_date must be YYYY-MM-DD format if a date is mentioned, otherwise null
- analytics_query and doc_query: copy the user's question verbatim
- Return ONLY valid JSON, no markdown fences, no explanation
"""


def supervisor_node(state: OrchestraState) -> OrchestraState:
    user_message = state["user_message"]
    orch_log.log(NODE, f'Received: "{user_message}"')

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    t0 = time.time()

    response = client.chat.completions.create(
        model=os.getenv("SUPERVISOR_LLM", "gpt-4o-mini"),
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user",   "content": user_message},
        ],
        response_format={"type": "json_object"},
        temperature=0,
    )

    elapsed = time.time() - t0
    raw = response.choices[0].message.content.strip()

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        orch_log.log(NODE, f"JSON parse error: {e} — raw: {raw[:200]}")
        state["route"] = "document_qa"
        state["doc_query"] = user_message
        return state

    route = parsed.get("route", "document_qa")
    orch_log.log(NODE, f"Route → {route.upper()}  ({elapsed:.2f}s)")

    state["route"] = route

    if route == "offer_letter":
        state["offer_firstname"]   = parsed.get("offer_firstname")
        state["offer_lastname"]    = parsed.get("offer_lastname")
        state["offer_designation"] = parsed.get("offer_designation")
        raw_salary = parsed.get("offer_salary")
        state["offer_salary"] = float(raw_salary) if raw_salary is not None else None
        state["offer_start_date"]  = parsed.get("offer_start_date")
        orch_log.log(
            NODE,
            f"Extracted: {state['offer_firstname']} {state['offer_lastname']} | "
            f"{state['offer_designation']} | salary={state['offer_salary']} | "
            f"start={state['offer_start_date']}",
        )

    elif route == "analytics":
        state["analytics_query"] = parsed.get("analytics_query") or user_message
        orch_log.log(NODE, f'analytics_query="{state["analytics_query"]}"')

    else:
        state["doc_query"] = parsed.get("doc_query") or user_message
        orch_log.log(NODE, f'doc_query="{state["doc_query"]}"')

    return state
