import json
import os
import time
import unicodedata
from datetime import date
from pathlib import Path

from openai import OpenAI
from fpdf import FPDF

from src.orchestra.state import OrchestraState
from src.orchestra import logger as orch_log

# ── Unicode → latin-1 sanitizer ──────────────────────────────────────────────
# fpdf2's built-in Helvetica/Times fonts are latin-1 only.
# The LLM often outputs em dashes, curly quotes, ellipsis, etc.
# Map known offenders to safe ASCII equivalents, then strip anything remaining
# that is outside latin-1.
_UNICODE_MAP = str.maketrans({
    "\u2014": "-",   # em dash        —
    "\u2013": "-",   # en dash        –
    "\u2012": "-",   # figure dash    ‒
    "\u2011": "-",   # non-breaking hyphen
    "\u2010": "-",   # hyphen         ‐
    "\u2018": "'",   # left single quote  '
    "\u2019": "'",   # right single quote '
    "\u201c": '"',   # left double quote  "
    "\u201d": '"',   # right double quote "
    "\u2026": "...", # ellipsis       …
    "\u2022": "-",   # bullet         •
    "\u00b7": "-",   # middle dot     ·
    "\u00a0": " ",   # non-breaking space
    "\u2122": "(TM)",# trade mark     ™
    "\u00ae": "(R)", # registered     ®
    "\u00a9": "(C)", # copyright      ©
})


def _sanitize(text: str) -> str:
    """Replace common Unicode characters with ASCII equivalents, then drop
    anything that cannot be encoded in latin-1 (fpdf2 Helvetica limit)."""
    text = text.translate(_UNICODE_MAP)
    # Normalise accented letters to base ASCII where possible
    text = unicodedata.normalize("NFKD", text)
    return text.encode("latin-1", errors="ignore").decode("latin-1")

NODE = "OFFER_AGENT "

OUTPUTS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "outputs" / "offer_letters"
STATE_JSON  = Path(__file__).resolve().parent.parent.parent.parent / "outputs" / "state.json"

_LETTER_SYSTEM = """You are a professional HR writer at SampleTest Softwarehouse, a software development company
based in Lahore, Pakistan.

Write a formal, warm, one-page offer letter for the candidate using the details provided.
The letter must include:
1. A welcoming opening paragraph
2. The role and responsibilities paragraph (keep generic but relevant to the designation)
3. Compensation details (monthly salary)
4. Start date (if provided) or "as mutually agreed"
5. A brief paragraph about SampleTest Softwarehouse's culture and growth opportunities
6. Acceptance instructions (sign and return within 7 days)
7. Closing with "Warm regards" and "HR Department, SampleTest Softwarehouse"

IMPORTANT FORMATTING RULES:
- Write in plain paragraphs only. No markdown, no bullet points, no headers.
- Use only basic ASCII punctuation: use a plain hyphen (-) instead of em dash or en dash.
- Use straight apostrophes (') and straight quotes ("), never curly/smart quotes.
- Do not use ellipsis character (...) or any Unicode symbols.
- Keep it professional and concise (around 300-350 words)."""


def _load_state_json() -> dict:
    if STATE_JSON.exists():
        try:
            with open(STATE_JSON, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"offer_letters": [], "analytics": None}


def _save_state_json(data: dict) -> None:
    STATE_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _generate_pdf(
    firstname: str,
    lastname: str,
    designation: str,
    salary: float,
    start_date: str | None,
    letter_body: str,
) -> Path:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    filename = f"{firstname}_{lastname}_{timestamp}.pdf"
    filepath = OUTPUTS_DIR / filename

    pdf = FPDF()
    pdf.set_margins(20, 20, 20)
    pdf.add_page()

    # ── Company header ────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(30, 64, 175)
    pdf.cell(0, 10, "SampleTest Softwarehouse", ln=True, align="C")

    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(0, 5, "XYZ Street, Lahore, Pakistan", ln=True, align="C")
    pdf.cell(0, 5, "www.sampletest-softwarehouse.com  |  hr@sampletest-softwarehouse.com", ln=True, align="C")

    pdf.set_draw_color(30, 64, 175)
    pdf.set_line_width(0.5)
    pdf.line(20, pdf.get_y() + 3, 190, pdf.get_y() + 3)
    pdf.ln(8)

    # ── Date ─────────────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 6, date.today().strftime("%B %d, %Y"), ln=True)
    pdf.ln(4)

    # ── Addressee ─────────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 6, _sanitize(f"{firstname} {lastname}"), ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, _sanitize(f"Re: Offer of Employment - {designation}"), ln=True)
    pdf.ln(4)

    # ── Salutation ────────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, _sanitize(f"Dear {firstname},"), ln=True)
    pdf.ln(3)

    # ── Letter body ──────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 6, _sanitize(letter_body))
    pdf.ln(6)

    # ── Compensation summary box ──────────────────────────────────────────────
    pdf.set_fill_color(240, 245, 255)
    pdf.set_draw_color(30, 64, 175)
    pdf.set_line_width(0.3)
    box_y = pdf.get_y()
    pdf.rect(20, box_y, 170, 20, style="DF")
    pdf.set_xy(25, box_y + 4)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(60, 6, "Monthly Salary:")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"{salary:,.0f}", ln=True)
    if start_date:
        pdf.set_xy(25, box_y + 11)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(60, 6, "Proposed Start Date:")
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 6, _sanitize(start_date), ln=True)
    pdf.ln(10)

    # ── Signature ─────────────────────────────────────────────────────────────
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, "Warm regards,", ln=True)
    pdf.ln(8)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "HR Department", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, "SampleTest Softwarehouse", ln=True)
    pdf.cell(0, 6, "hr@sampletest-softwarehouse.com", ln=True)

    # ── Footer line ───────────────────────────────────────────────────────────
    pdf.set_y(-20)
    pdf.set_draw_color(30, 64, 175)
    pdf.set_line_width(0.3)
    pdf.line(20, pdf.get_y(), 190, pdf.get_y())
    pdf.set_font("Helvetica", "I", 8)
    pdf.set_text_color(120, 120, 120)
    pdf.cell(0, 8, "Confidential - This letter is intended solely for the named recipient.", align="C")

    pdf.output(str(filepath))
    return filepath


def offer_agent_node(state: OrchestraState) -> OrchestraState:
    firstname   = state.get("offer_firstname") or "Candidate"
    lastname    = state.get("offer_lastname")  or ""
    designation = state.get("offer_designation") or "Team Member"
    salary      = state.get("offer_salary") or 0.0
    start_date  = state.get("offer_start_date")

    orch_log.log(
        NODE,
        f"Received: {firstname} {lastname} | {designation} | salary={salary} | start={start_date}",
    )

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    # ── LLM call: generate letter body ───────────────────────────────────────
    orch_log.log(NODE, "LLM call: generating offer letter body")
    t0 = time.time()

    start_text = start_date if start_date else "as mutually agreed"
    user_prompt = (
        f"Candidate Name: {firstname} {lastname}\n"
        f"Designation: {designation}\n"
        f"Monthly Salary: {salary:,.0f}\n"
        f"Start Date: {start_text}\n\n"
        "Write the offer letter body now."
    )

    resp = client.chat.completions.create(
        model=os.getenv("LLM_CHOICE", "gpt-4.1-mini"),
        messages=[
            {"role": "system", "content": _LETTER_SYSTEM},
            {"role": "user",   "content": user_prompt},
        ],
        temperature=0.7,
    )
    letter_body = resp.choices[0].message.content.strip()
    state["offer_letter_body"] = letter_body
    orch_log.log(NODE, f"Letter body generated ({len(letter_body)} chars, {time.time()-t0:.1f}s)")

    # ── Render PDF ────────────────────────────────────────────────────────────
    orch_log.log(NODE, "fpdf2: rendering A4 PDF")
    pdf_path = _generate_pdf(firstname, lastname, designation, salary, start_date, letter_body)
    state["offer_pdf_path"] = str(pdf_path)
    orch_log.log(NODE, f"PDF saved → {pdf_path}  ✓")

    # ── Update shared state.json ──────────────────────────────────────────────
    shared = _load_state_json()
    if "offer_letters" not in shared:
        shared["offer_letters"] = []
    from datetime import datetime
    shared["offer_letters"].append({
        "path":    str(pdf_path),
        "name":    f"{firstname} {lastname}",
        "created": datetime.now().isoformat(),
    })
    _save_state_json(shared)
    orch_log.log(NODE, "outputs/state.json updated  ✓")

    state["voice_response"] = (
        f"The offer letter for {firstname} {lastname} has been generated. "
        "Please click Offer Letters in the sidebar to download the PDF."
    )
    return state
