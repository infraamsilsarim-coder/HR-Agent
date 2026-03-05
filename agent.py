import os   
import sys
import asyncio
import logging
import time
from pathlib import Path
from dotenv import load_dotenv                         # for loading environment variables -keeping important credentials out  of code
from livekit import agents                                   # provides agent framework
from livekit.agents import Agent, AgentSession, RunContext  # agent  # this will be the the base class for our voice assitant logic.    # agentsession that   # the live session that connects our Agent with livekit room      # RunContext — represents the runtime environment for your agent while it’s running ( runtime info )
from livekit.agents.llm import function_tool                 # Decorator that turns a Python function into a callable tool for the LLM.
from livekit.plugins import openai, deepgram, silero  # silero - Provides offline speech detection and voice activity detection (VAD) — i.e., helps detect when a person starts or stops talking.
from src.prompt.instructions import INSTRUCTIONS
from src.database.database import SessionLocal   
from src.utils.employee_crud_operations import onboard, search_employee_by_name, search_data, update_data, delete_data                        
from src.orchestra.state import OrchestraState
from src.orchestra.graph import advanced_graph

# Load environment variables
load_dotenv(".env")

# --- File logging for Streamlit UI ---
# FIX: Changed from "sampletest-crud-agent" to "sampletest-hr-agent".
# LiveKit dispatches jobs by agent_name. The Streamlit frontend sends jobs to
# "sampletest-hr-agent", so any worker registered under a different name is simply
# ignored — it never receives a job request and shuts down idle.
AGENT_NAME = "sampletest-hr-agent"
LOG_DIR = Path(__file__).resolve().parent / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "agent.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("crud_agent")


def get_db():                             # in agent
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Cache: request_string → (voice_response, timestamp)
# Prevents the LLM from re-running the full pipeline when it re-invokes the
# same tool within _DEDUP_WINDOW seconds (e.g. after a false interruption).
_recent_requests: dict[str, tuple[str, float]] = {}
_DEDUP_WINDOW = 60  # seconds


class HRAssistant(Agent):
    """Voice assistant representing SampleTest Softwarehouse — a software development company."""

    def __init__(self):
        super().__init__(
            instructions=INSTRUCTIONS
        )
        self._advanced_busy = False   # blocks concurrent duplicate calls

    @staticmethod                 
    def get_db():                           
        db = SessionLocal()
        try:
            yield db               
        finally:
            db.close()

    # create implementation
    @function_tool
    async def onboard_employee(self, context: RunContext, firstname : str, lastname : str, designation : str, salary : float) -> str:
        """Onboard/add/create a new employee to the company
        Args:
            firstname:   Employee's first name.
            lastname:    Employee's last name.
            designation: Job title or role.
            salary:      Monthly salary.
        """    
        with SessionLocal() as db:
            return onboard(firstname, lastname, designation, salary, db)
        
    
    # read implementation
    @function_tool
    async def search_employeeid_by_name(self, context: RunContext, query_name: str) -> list[dict]:
        """
        Search employees by first name, last name, or full name and retrieve their ids to fetch data later.
        
        Args:
            query_name: Can be first name, last name, or full name (possibly misspelled by STT).
        
        Returns:
            List of employee IDs matching the query and then use these ids to fetch data later.
        """
        with SessionLocal() as db:
            return search_employee_by_name(query_name, db)

    # read implementation
    @function_tool
    async def search_employee_by_id(self, context: RunContext, employee_id: int) -> dict:
        """
        Fetch full employee details by ID.
        """     
        with SessionLocal() as db:
            return search_data(employee_id, db)
        
    # update implementation
    @function_tool
    async def update_employee_by_id(
    self, 
        context: RunContext, 
        employee_id: int,
        firstname: str | None = None,
        lastname: str | None = None,
        designation: str | None = None,
        salary: float | None = None
    ) -> dict:
        """
        Update an employee's information given their ID.
        
        Args:
            employee_id: ID of the employee to update.
            firstname: New first name (optional).
            lastname: New last name (optional).
            designation: New designation (optional).
            salary: New salary (optional).
        
        Returns:
            Dictionary with success or error message and updated data.
        """       
        with SessionLocal() as db:
            return update_data(employee_id, firstname, lastname, designation, salary, db)
        
    # delete implementation
    @function_tool
    async def delete_employee_by_id(self, context: RunContext, employee_id: int) -> dict:
        """
        Delete an employee from the database by their ID.
        
        Args:
            employee_id: ID of the employee to delete.
        
        Returns:
            Dictionary with success or error message.
        """    
        with SessionLocal() as db:    
            return delete_data(employee_id, db)
        

    # ─────────────────────────────────────────────────────────────────────────
    # TASKS 2, 3, 4 — LangGraph orchestration gateway
    # ─────────────────────────────────────────────────────────────────────────

    @function_tool
    async def handle_advanced_request(
        self, context: RunContext, request: str
    ) -> str:
        """Handle any advanced HR request that is NOT a simple employee record operation.
        Call this tool when the user asks for:
        - An offer letter or job proposal (collect name, designation, salary first,
          then call with a summary string of all details).
        - Analytics or statistics about employees (counts, averages, salary ranges, etc.). 
        - Questions about company policies, leave, benefits, or general SampleTest Softwarehouse information.
        Args:
            request: Full natural-language description of the request with all
                     collected details included (e.g. names, figures, questions verbatim).
        """
        logger.info("handle_advanced_request invoked: %s", request[:120])

        # Guard 1: busy flag — blocks a duplicate call that arrives while
        # the pipeline is still running (concurrent re-invocation)
        if self._advanced_busy:
            logger.info("handle_advanced_request: busy, ignoring duplicate call")
            return "I'm already working on that, please hold on."

        # Guard 2: dedup cache — blocks a duplicate call that arrives shortly
        # after the pipeline already completed (sequential re-invocation)
        cached = _recent_requests.get(request)
        if cached and (time.time() - cached[1]) < _DEDUP_WINDOW:
            logger.info("handle_advanced_request: returning cached response for duplicate call")
            return cached[0]

        self._advanced_busy = True
        try:
            # await context.session.say(
            #     "This will take a few seconds, kindly wait.",
            #     allow_interruptions=False,
            # )
            initial_state: OrchestraState = {
                "user_message":      request,
                "route":             None,
                "voice_response":    None,
                "offer_firstname":   None,
                "offer_lastname":    None,
                "offer_designation": None,
                "offer_salary":      None,
                "offer_start_date":  None,
                "offer_letter_body": None,
                "offer_pdf_path":    None,
                "analytics_query":   None,
                "analytics_sql":     None,
                "analytics_rows":    None,
                "analytics_report":  None,
                "doc_query":         None,
                "doc_answer":        None,
            }
            result = await asyncio.to_thread(advanced_graph.invoke, initial_state)
            response = result.get("voice_response") or "I'm sorry, something went wrong processing your request."
            _recent_requests[request] = (response, time.time())
            return response
        finally:
            self._advanced_busy = False

        

async def entrypoint(ctx: agents.JobContext):     # This is the main async function executed when the agent worker starts.
    """Entry point for the agent."""              # ctx (JobContext) contains room information (like user session, room name, etc.).
    logger.info("==== LiveKit Room Info ====")
    logger.info("Room Name: %s", ctx.room.name)
    logger.info("Room SID: %s", ctx.room.sid)
    logger.info("Voice session starting - agent connecting to room")

    session = AgentSession(                      
        stt=deepgram.STT(model="nova-2"),         
        llm=openai.LLM(model=os.getenv("LLM_CHOICE", "gpt-4.1-mini")),
        tts=openai.TTS(voice="shimmer", speed=1.1),
        vad=silero.VAD.load(),
        # Interruption tuning — prevents "Hello?" / "Yeah." from cancelling active speech
        allow_interruptions=True,
        min_interruption_duration=1.5,   # user must speak for 1.5s to trigger an interruption
        min_interruption_words=3,        # user must say at least 3 words to interrupt
        min_endpointing_delay=1.5,       # wait 1.5s of silence before treating turn as finished
    )

    # Start the session         # Connects your SampleTestAssistant() instance to the LiveKit room
    await session.start(
        room=ctx.room,
        agent=HRAssistant()
    )

    # Generate initial greeting
    logger.info("Generating initial greeting...")
    await session.generate_reply(
        instructions="You must say \"Welcome, I'm the SampleTest Softwarehouse HR Assistant — I can manage employee records in the database, generate professional offer letters, run analytics and insights on workforce data, and answer any HR or company policy questions you may have.\""
        
    )
    logger.info("Agent ready - voice conversation active")

if __name__ == "__main__":
    # LiveKit CLI requires a subcommand (start, dev, console, connect). Default to 'dev' if none given.
    if len(sys.argv) == 1:
        sys.argv.append("dev")
    logger.info("CRUD Agent worker starting (agent_name=%s). Voice triggers when user joins room.", AGENT_NAME)
    # Run the agent - agent_name enables explicit dispatch (voice only when user connects via Go button)
    try:
        agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint, agent_name=AGENT_NAME))
    except TypeError:
        # Fallback if WorkerOptions doesn't support agent_name
        agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))

