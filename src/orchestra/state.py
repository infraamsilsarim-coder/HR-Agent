from typing import TypedDict, Optional, List, Literal


class OrchestraState(TypedDict):
    # Set by handle_advanced_request function_tool before invoking the graph
    user_message: str

    # Set by Supervisor node — drives the conditional edge
    route: Optional[Literal["offer_letter", "analytics", "document_qa"]]

    # Final spoken reply — every terminal node must set this before returning
    voice_response: Optional[str]

    # ── Offer Letter fields ──────────────────────────────────────────────────
    # Set by Supervisor after extracting from user_message
    offer_firstname:   Optional[str]
    offer_lastname:    Optional[str]
    offer_designation: Optional[str]
    offer_salary:      Optional[float]
    offer_start_date:  Optional[str]
    # Set by offer_agent node
    offer_letter_body: Optional[str]   # raw LLM text
    offer_pdf_path:    Optional[str]   # absolute path to saved PDF

    # ── Analytics fields ─────────────────────────────────────────────────────
    # Set by Supervisor
    analytics_query: Optional[str]
    # Set by analysis_agent node
    analytics_sql:   Optional[str]
    analytics_rows:  Optional[List[dict]]
    analytics_report: Optional[str]

    # ── Document Q&A fields ──────────────────────────────────────────────────
    # Set by Supervisor
    doc_query:  Optional[str]
    # Set by doc_qa_agent node
    doc_answer: Optional[str]
