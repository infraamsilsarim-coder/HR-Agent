"""
HR Agent — Streamlit UI

Pages (sidebar nav):
  🔊 Voice        — 3D animated sphere + agent logs
  🗄️  Database    — Employee CRUD table
  📄 Offer Letters — Download generated PDFs
  📊 Analytics    — Latest analytics report
  💬 User Queries — Text-based query interface

The LiveKit voice connection lives in a persistent sidebar iframe.
It stays alive regardless of which page is active.
Only the Disconnect button in the sidebar terminates the session.

Speaking state is communicated to the Voice page's 3D sphere via localStorage,
shared between same-origin iframes in Streamlit.
"""

import asyncio
import json
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv(".env")

ROOM_NAME      = "hr-agent-room"
AGENT_NAME     = "sampletest-hr-agent"
LOG_FILE       = Path(__file__).resolve().parent / "logs" / "agent.log"
ORCH_LOG       = Path(__file__).resolve().parent / "logs" / "orchestra.log"
STATE_JSON     = Path(__file__).resolve().parent / "outputs" / "state.json"
ANALYTICS_JSON = Path(__file__).resolve().parent / "outputs" / "analytics" / "latest.json"

NAV_OPTIONS = ["🔊 Voice", "🗄️ Database", "📄 Offer Letters", "📊 Analytics", "💬 User Queries"]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _load_state() -> dict:
    if STATE_JSON.exists():
        try:
            with open(STATE_JSON, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"offer_letters": [], "analytics": None, "user_queries": []}


def get_employee_data():
    try:
        from src.database.database import SessionLocal
        from src.database.models import EmployeeData
        db = SessionLocal()
        try:
            rows = db.query(EmployeeData).order_by(EmployeeData.id).all()
            return [
                {
                    "ID":            r.id,
                    "First Name":    r.firstname,
                    "Last Name":     r.lastname,
                    "Designation":   r.designation,
                    "Salary":  r.salary,
                }
                for r in rows
            ], None
        finally:
            db.close()
    except Exception as e:
        return [], str(e)


def delete_livekit_room():
    """Delete the LiveKit room, evicting the agent so no stale process remains."""
    try:
        from livekit.api import LiveKitAPI, DeleteRoomRequest
    except ImportError:
        return

    url        = os.getenv("LIVEKIT_URL")
    api_key    = os.getenv("LIVEKIT_API_KEY")
    api_secret = os.getenv("LIVEKIT_API_SECRET")

    if not all([url, api_key, api_secret]):
        return

    api_url = url.replace("wss://", "https://").replace("ws://", "http://")

    async def _delete():
        lk = LiveKitAPI(url=api_url, api_key=api_key, api_secret=api_secret)
        try:
            await lk.room.delete_room(DeleteRoomRequest(room=ROOM_NAME))
        except Exception:
            pass  # room may already be gone — that's fine
        finally:
            await lk.aclose()

    try:
        _run_query_async(_delete())
    except Exception:
        pass


def generate_livekit_token():
    try:
        from livekit.api import AccessToken, VideoGrants, LiveKitAPI
        from livekit.api.agent_dispatch_service import CreateAgentDispatchRequest
    except ImportError:
        st.error("Install livekit-api: `pip install livekit-api`")
        return None, None

    url        = os.getenv("LIVEKIT_URL")
    api_key    = os.getenv("LIVEKIT_API_KEY")
    api_secret = os.getenv("LIVEKIT_API_SECRET")

    if not all([url, api_key, api_secret]):
        st.error("Configure LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET in .env")
        return None, None

    api_url = url.replace("wss://", "https://").replace("ws://", "http://")

    async def _dispatch():
        lk = LiveKitAPI(url=api_url, api_key=api_key, api_secret=api_secret)
        await lk.agent_dispatch.create_dispatch(
            CreateAgentDispatchRequest(agent_name=AGENT_NAME, room=ROOM_NAME)
        )
        await lk.aclose()

    try:
        asyncio.run(_dispatch())
    except Exception as e:
        st.warning(f"Agent dispatch skipped: {e}")

    token = (
        AccessToken(api_key=api_key, api_secret=api_secret)
        .with_identity("streamlit-user")
        .with_name("HR User")
        .with_grants(VideoGrants(room_join=True, room=ROOM_NAME))
        .to_jwt()
    )
    return token, url


def _run_query_async(coro):
    """Run an async coroutine from sync Streamlit context."""
    try:
        return asyncio.run(coro)
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()


def _read_log_tail(path: Path, n: int = 80) -> str:
    if not path.exists():
        return "(No log file yet)"
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        tail = lines[-n:] if len(lines) > n else lines
        return "".join(tail) or "(Empty)"
    except Exception as e:
        return f"Error reading log: {e}"


def _read_log_from_offset(path: Path, offset: int) -> str:
    """Read log lines written after `offset` bytes — i.e. only this session."""
    if not path.exists():
        return "(No orchestra log yet)"
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            content = f.read().decode("utf-8", errors="replace")
        return content.strip() or "(No orchestra activity yet this session)"
    except Exception as e:
        return f"Error reading log: {e}"


@st.fragment(run_every=2)
def _orch_log_panel():
    """Auto-refreshing orchestra log panel — re-runs every 2 seconds."""
    col_l, col_r = st.columns([6, 1])
    with col_l:
        st.markdown('<div class="page-title" style="font-size:1rem;">📡 Orchestra Logs</div>',
                    unsafe_allow_html=True)
    with col_r:
        if st.button("↺", key="refresh_orch_log"):
            st.rerun(scope="fragment")
    orch_log = _read_log_from_offset(ORCH_LOG, st.session_state.orch_log_offset)
    st.code(orch_log, language="log")


# ── HTML components ────────────────────────────────────────────────────────────

def get_persistent_voice_html(token: str, ws_url: str) -> str:
    """
    Sidebar iframe — always rendered when voice session is active.
    Handles WebRTC audio I/O and detects agent speaking via ActiveSpeakersChanged.
    Writes speaking state to localStorage so the Voice page sphere can poll it.
    """
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <script src="https://cdn.jsdelivr.net/npm/livekit-client@2/dist/livekit-client.umd.js"></script>
</head>
<body style="margin:0;padding:6px 8px;background:#000;font-family:monospace;">
  <span id="dot" style="font-size:11px;color:#4ade80;">⬤ Connecting...</span>
  <div id="audio-container" style="display:none;"></div>
  <script>
  (function() {{
    const token = "{token}";
    const url   = "{ws_url}";
    const room  = new LivekitClient.Room();
    const dot   = document.getElementById("dot");
    const audio = document.getElementById("audio-container");

    function playTrack(track) {{
      if (track.kind === LivekitClient.Track.Kind.Audio) {{
        const el = track.attach();
        el.autoplay = true;
        el.style.display = "none";
        audio.appendChild(el);
        el.play().catch(() => {{}});
      }}
    }}

    /* Write speaking flag to localStorage — polled by Voice page sphere */
    function setSpeaking(val) {{
      try {{ localStorage.setItem('lk_agent_speaking', val ? '1' : '0'); }} catch(e) {{}}
    }}

    room.on(LivekitClient.RoomEvent.TrackSubscribed,        (track) => playTrack(track));
    room.on(LivekitClient.RoomEvent.ActiveSpeakersChanged,  (speakers) => {{
      /* Agent is the remote participant; local = streamlit-user */
      setSpeaking(speakers.some(p => !p.isLocal));
    }});

    room.on(LivekitClient.RoomEvent.Connected, () => {{
      dot.textContent  = "⬤ Connected";
      dot.style.color  = "#4ade80";
      for (const p of room.remoteParticipants.values())
        for (const pub of p.audioTrackPublications.values())
          if (pub.track) playTrack(pub.track);
      room.localParticipant.setMicrophoneEnabled(true).catch(() => {{}});
      setSpeaking(false);
    }});

    room.on(LivekitClient.RoomEvent.Disconnected, () => {{
      dot.textContent = "⬤ Disconnected";
      dot.style.color = "#ef4444";
      setSpeaking(false);
    }});

    room.connect(url, token).catch(err => {{
      dot.textContent = "⬤ Error: " + err.message;
      dot.style.color = "#ef4444";
    }});
  }})();
  </script>
</body>
</html>"""


def get_voice_sphere_html() -> str:
    """
    Voice page full-screen component.
    3D sphere breathing when agent is listening, vibrating when speaking.
    Polls localStorage every 100 ms for speaking state written by sidebar iframe.
    """
    return """<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <style>
    * { margin: 0; padding: 0; box-sizing: border-box; }

    body {
      background: #000;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      height: 100vh;
      overflow: hidden;
    }

    /* ── Outer ambient rings ── */
    .ring {
      position: absolute;
      border-radius: 50%;
      border: 1px solid rgba(96, 165, 250, 0.12);
      animation: ring-breathe 4s ease-in-out infinite;
      pointer-events: none;
    }
    .ring-1 { width: 330px; height: 330px; animation-delay: 0s;    }
    .ring-2 { width: 410px; height: 410px; animation-delay: 0.6s;  }
    .ring-3 { width: 490px; height: 490px; animation-delay: 1.2s;  }
    @keyframes ring-breathe {
      0%, 100% { opacity: 0.25; transform: scale(1);    }
      50%       { opacity: 0.55; transform: scale(1.02); }
    }

    /* ── Wrapper centres rings + sphere ── */
    .sphere-wrapper {
      position: relative;
      display: flex;
      align-items: center;
      justify-content: center;
      width: 490px;
      height: 490px;
    }

    /* ── Main 3D sphere ── */
    #sphere {
      width: 240px;
      height: 240px;
      border-radius: 50%;
      position: relative;
      z-index: 10;
      background: radial-gradient(
        circle at 35% 30%,
        #bfdbfe 0%,
        #60a5fa 20%,
        #3b82f6 42%,
        #1d4ed8 65%,
        #1e3a8a 85%,
        #0a1628 100%
      );
      box-shadow:
        0 0  60px rgba(59, 130, 246, 0.50),
        0 0 120px rgba(59, 130, 246, 0.20),
        inset -25px -20px 60px rgba(0,   0,   0,   0.65),
        inset  12px  10px 30px rgba(147, 197, 253, 0.18);
      transition: box-shadow 0.35s ease;
    }

    /* Specular highlight */
    #sphere::before {
      content: '';
      position: absolute;
      top: 11%; left: 19%;
      width: 36%; height: 26%;
      background: radial-gradient(ellipse, rgba(255,255,255,0.48) 0%, transparent 70%);
      border-radius: 50%;
    }

    /* ── LISTENING — slow breathing ── */
    #sphere.listening {
      animation: breathe 3.5s ease-in-out infinite;
    }
    @keyframes breathe {
      0%, 100% {
        transform: scale(1);
        box-shadow:
          0 0  60px rgba(59,130,246,0.50), 0 0 120px rgba(59,130,246,0.20),
          inset -25px -20px 60px rgba(0,0,0,0.65),
          inset  12px  10px 30px rgba(147,197,253,0.18);
      }
      50% {
        transform: scale(1.045);
        box-shadow:
          0 0  90px rgba(59,130,246,0.70), 0 0 170px rgba(59,130,246,0.30),
          inset -25px -20px 60px rgba(0,0,0,0.60),
          inset  12px  10px 30px rgba(147,197,253,0.25);
      }
    }

    /* ── SPEAKING — fast vibrate + bright corona ── */
    #sphere.speaking {
      animation: speak-vibe 0.10s linear infinite;
      box-shadow:
        0 0 110px rgba(96, 165, 250, 0.90),
        0 0 220px rgba(59, 130, 246, 0.45),
        inset -25px -20px 60px rgba(0,  0,  0,  0.50),
        inset  12px  10px 30px rgba(147,197,253,0.32);
    }
    @keyframes speak-vibe {
      0%   { transform: scale(1.03) translate( 0px,  0px); }
      20%  { transform: scale(1.05) translate(-2px,  1px); }
      40%  { transform: scale(1.04) translate( 2px, -1px); }
      60%  { transform: scale(1.06) translate(-1px, -2px); }
      80%  { transform: scale(1.04) translate( 1px,  2px); }
      100% { transform: scale(1.03) translate( 0px,  0px); }
    }

    /* ── State label ── */
    #state-label {
      margin-top: 36px;
      font-size: 12px;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      font-family: 'SF Mono', 'Consolas', monospace;
      transition: color 0.4s;
    }
    #state-label.listening { color: #334155; }
    #state-label.speaking  { color: #60a5fa; }
    #state-label.idle      { color: #1e293b; }
  </style>
</head>
<body>
  <div class="sphere-wrapper">
    <div class="ring ring-3"></div>
    <div class="ring ring-2"></div>
    <div class="ring ring-1"></div>
    <div id="sphere" class="listening"></div>
  </div>
  <div id="state-label" class="listening">Listening</div>

  <script>
  (function() {
    const sphere = document.getElementById("sphere");
    const label  = document.getElementById("state-label");
    let   last   = "listening";

    function setState(s) {
      if (s === last) return;
      last = s;
      sphere.className = s;
      label.className  = s;
      label.textContent = s === "speaking" ? "Speaking" : "Listening";
    }

    /* Poll localStorage written by the persistent sidebar iframe */
    setInterval(() => {
      try {
        const speaking = localStorage.getItem('lk_agent_speaking') === '1';
        setState(speaking ? "speaking" : "listening");
      } catch(e) {}
    }, 100);
  })();
  </script>
</body>
</html>"""


# ── Page config ────────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="HR Agent",
    page_icon="🎙️",
    layout="wide",
)

# Full black theme CSS
st.markdown("""
<style>
/* ── Global background ── */
.stApp, [data-testid="stAppViewContainer"] {
    background-color: #000000 !important;
    color: #cbd5e1 !important;
}

/* ── Top header & toolbar ── */
[data-testid="stHeader"] {
    background-color: #000000 !important;
}
[data-testid="stToolbar"] {
    background-color: #000000 !important;
}
header[data-testid="stHeader"] * {
    color: #cbd5e1 !important;
}

/* ── Main content area ── */
[data-testid="stMain"],
[data-testid="block-container"] {
    background-color: #000000 !important;
}

/* ── Sidebar ── */
[data-testid="stSidebar"] {
    background-color: #080808 !important;
    border-right: 1px solid #1e293b !important;
    min-width: 230px !important;
    max-width: 270px !important;
}
[data-testid="stSidebar"] * { color: #94a3b8 !important; }
[data-testid="stSidebar"] .sidebar-title {
    font-size: 1rem !important;
    font-weight: 700 !important;
    color: #e2e8f0 !important;
    letter-spacing: 0.04em;
}

/* ── Radio buttons ── */
[data-testid="stRadio"] label { color: #64748b !important; font-size: 0.88rem !important; }
[data-testid="stRadio"] label:hover { color: #94a3b8 !important; }

/* ── Buttons ── */
.stButton > button {
    background: #0f172a !important;
    color: #94a3b8 !important;
    border: 1px solid #1e293b !important;
    border-radius: 6px !important;
    font-size: 0.85rem !important;
}
.stButton > button:hover {
    background: #1e293b !important;
    color: #e2e8f0 !important;
    border-color: #334155 !important;
}
[data-testid="stBaseButton-primary"] > button,
button[kind="primary"] {
    background: #1d4ed8 !important;
    color: #fff !important;
    border: none !important;
}
button[kind="primary"]:hover {
    background: #2563eb !important;
}

/* Danger / disconnect button */
.disconnect-btn > button {
    background: #450a0a !important;
    color: #fca5a5 !important;
    border: 1px solid #7f1d1d !important;
}
.disconnect-btn > button:hover {
    background: #7f1d1d !important;
    color: #fecaca !important;
}

/* ── Text inputs ── */
.stTextInput input, .stTextArea textarea {
    background: #0d1117 !important;
    color: #e2e8f0 !important;
    border: 1px solid #1e293b !important;
    border-radius: 6px !important;
}
.stTextInput input:focus, .stTextArea textarea:focus {
    border-color: #3b82f6 !important;
    box-shadow: 0 0 0 2px rgba(59,130,246,0.25) !important;
}

/* ── Dataframe ── */
[data-testid="stDataFrame"] { background: #0a0f1a !important; }
[data-testid="stDataFrame"] * { color: #94a3b8 !important; }

/* ── Code blocks ── */
.stCode, [data-testid="stCode"] {
    background: #0d1117 !important;
    border: 1px solid #1e293b !important;
}
code { color: #7dd3fc !important; }

/* ── Info / warning / error boxes ── */
[data-testid="stAlert"] { background: #0a1628 !important; border-color: #1e3a8a !important; color: #ffffff !important; }
[data-testid="stAlert"] p { color: #ffffff !important; }
.stInfo  { background: #0a1628 !important; border-left-color: #3b82f6 !important; }
.stError { background: #1a0a0a !important; border-left-color: #ef4444 !important; }

/* ── Dividers ── */
hr { border-color: #1e293b !important; }

/* ── Expander ── */
[data-testid="stExpander"] {
    background: #080808 !important;
    border: 1px solid #1e293b !important;
    border-radius: 6px !important;
}

/* ── Download button ── */
[data-testid="stDownloadButton"] > button {
    background: #0f2a1a !important;
    color: #4ade80 !important;
    border: 1px solid #14532d !important;
}
[data-testid="stDownloadButton"] > button:hover {
    background: #14532d !important;
}

/* ── Headings ── */
h1, h2, h3, h4 { color: #e2e8f0 !important; }
.page-title {
    font-size: 1.55rem;
    font-weight: 700;
    color: #f1f5f9 !important;
    margin-bottom: 0.3rem;
}
p, span, label, caption { color: #64748b !important; }
</style>
""", unsafe_allow_html=True)


# ── Session state ──────────────────────────────────────────────────────────────

for key, default in [
    ("token_generated", False),
    ("voice_token",     None),
    ("voice_url",       None),
    ("query_history",   []),
    ("dispatch_done",   False),
]:
    if key not in st.session_state:
        st.session_state[key] = default

# Snapshot orchestra.log size at session start so UI only shows current session logs
if "orch_log_offset" not in st.session_state:
    st.session_state.orch_log_offset = ORCH_LOG.stat().st_size if ORCH_LOG.exists() else 0


# ── Sidebar ────────────────────────────────────────────────────────────────────

with st.sidebar:
    st.markdown('<div class="sidebar-title"> HR Agent</div>', unsafe_allow_html=True)
    st.divider()

    page = st.radio("nav", NAV_OPTIONS, label_visibility="collapsed")

    st.divider()

    if not st.session_state.token_generated:
        # Show Go button only when not connected
        go_btn = st.button("▶  Start Voice", use_container_width=True, type="primary")
    else:
        go_btn = False
        # Disconnect button — removing the iframe drops the WebRTC connection
        st.markdown('<div class="disconnect-btn">', unsafe_allow_html=True)
        if st.button("⏹  Disconnect", use_container_width=True):
            delete_livekit_room()
            st.session_state.token_generated = False
            st.session_state.dispatch_done   = False
            st.session_state.voice_token     = None
            st.session_state.voice_url       = None
            st.session_state.orch_log_offset = ORCH_LOG.stat().st_size if ORCH_LOG.exists() else 0
            st.rerun()
        st.markdown('</div>', unsafe_allow_html=True)

    # ── Persistent voice iframe ──────────────────────────────────────────────
    # This iframe is ALWAYS rendered here (in sidebar) when connected, regardless
    # of which page is active. It handles WebRTC audio and writes speaking state
    # to localStorage so the Voice page sphere can animate accordingly.
    if st.session_state.token_generated and st.session_state.voice_token:
        voice_html = get_persistent_voice_html(
            st.session_state.voice_token,
            st.session_state.voice_url,
        )
        st.components.v1.html(voice_html, height=30, scrolling=False)

    st.divider()


# ── Go button handler (runs after sidebar so session_state is set) ─────────────

if go_btn and not st.session_state.dispatch_done:
    # Mark both flags immediately — before any async work — so that
    # any Streamlit re-run triggered during dispatch sees the connected
    # state and cannot fire a second dispatch.
    st.session_state.dispatch_done   = True
    st.session_state.token_generated = True
    with st.spinner("Connecting to voice room..."):
        token, ws_url = generate_livekit_token()
    if token and ws_url:
        st.session_state.voice_token = token
        st.session_state.voice_url   = ws_url
    else:
        # Dispatch failed — reset flags so the button reappears
        st.session_state.dispatch_done   = False
        st.session_state.token_generated = False
    st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: VOICE
# ═══════════════════════════════════════════════════════════════════════════════
if page == "🔊 Voice":
    if not st.session_state.token_generated:
        # Not yet connected — centered call-to-action
        st.markdown("""
        <div style="
          display:flex; flex-direction:column; align-items:center;
          justify-content:center; height:60vh; text-align:center;
        ">
          <div style="font-size:4rem; margin-bottom:1rem;">🎙️</div>
          <div style="font-size:1.4rem; font-weight:700; color:#334155; margin-bottom:0.5rem;">
            No Active Session
          </div>
          <div style="font-size:0.9rem;">
            <span style="color:#ffffff !important;">Click </span><strong style="color:#3b82f6 !important;">▶ Start Voice</strong><span style="color:#ffffff !important;"> in the sidebar to begin.</span>
          </div>
        </div>
        """, unsafe_allow_html=True)
    else:
        # 3D animated sphere — breathing when listening, vibrating when agent speaks.
        # Polls localStorage every 100ms for the flag written by the sidebar iframe.
        st.components.v1.html(get_voice_sphere_html(), height=520, scrolling=False)

    # Logs section — auto-refreshes every 2 seconds via st.fragment
    st.divider()
    _orch_log_panel()


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: DATABASE
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "🗄️ Database":
    col_h, col_r = st.columns([6, 1])
    with col_h:
        st.markdown('<div class="page-title">🗄️ Employee Database</div>', unsafe_allow_html=True)
        st.markdown('<div style="color:#ffffff !important; font-size:0.95rem;">Live view of all employee records. Use the voice agent to add, update, or delete.</div>', unsafe_allow_html=True)
    with col_r:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("↺ Refresh", key="refresh_db"):
            st.rerun()

    emp_data, emp_error = get_employee_data()

    if emp_error:
        st.error(f"Could not load employee data: {emp_error}")
    elif emp_data:
        st.dataframe(emp_data, use_container_width=True, hide_index=True)
        st.markdown(f'<div style="color:#ffffff !important; font-size:0.8rem;">{len(emp_data)} employee(s) in the database.</div>', unsafe_allow_html=True)
    else:
        st.markdown("""
        <div style="
          display:flex; flex-direction:column; align-items:center;
          justify-content:center; padding:4rem; text-align:center;
        ">
          <div style="font-size:3rem; margin-bottom:1rem;">📭</div>
          <div style="color:#334155; font-size:0.95rem;">
            No employees yet. Ask the voice agent to onboard someone.
          </div>
        </div>
        """, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: OFFER LETTERS
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "📄 Offer Letters":
    col_h, col_r = st.columns([6, 1])
    with col_h:
        st.markdown('<div class="page-title">📄 Offer Letters</div>', unsafe_allow_html=True)
        st.markdown("Offer letters generated during voice sessions.")
    with col_r:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("↺ Refresh", key="refresh_offers"):
            st.rerun()

    shared_state  = _load_state()
    offer_letters = shared_state.get("offer_letters", [])

    if not offer_letters:
        st.markdown("""
        <div style="
          display:flex; flex-direction:column; align-items:center;
          justify-content:center; padding:4rem; text-align:center;
        ">
          <div style="font-size:3rem; margin-bottom:1rem;">📝</div>
          <div style="color:#334155; font-size:0.95rem;">
            No offer letters yet. Ask the voice agent to generate one.
          </div>
        </div>
        """, unsafe_allow_html=True)
    else:
        for entry in reversed(offer_letters):
            pdf_path = Path(entry.get("path", ""))
            name     = entry.get("name", "Unknown")
            created  = entry.get("created", "")[:19].replace("T", " ")

            with st.container(border=True):
                c1, c2 = st.columns([3, 2])
                with c1:
                    st.markdown(f'<div style="font-weight:700; color:#ffffff !important; font-size:1rem;">{name}</div>', unsafe_allow_html=True)
                    st.caption(f"Generated: {created}")
                with c2:
                    if pdf_path.exists():
                        with open(pdf_path, "rb") as f:
                            pdf_bytes = f.read()
                        st.download_button(
                            label="⬇️ Download PDF",
                            data=pdf_bytes,
                            file_name=pdf_path.name,
                            mime="application/pdf",
                            key=f"dl_{pdf_path.name}",
                            use_container_width=True,
                        )
                    else:
                        st.warning("File not found on disk.")

        st.divider()
        if st.button("🗑️ Clear history", key="clear_offers"):
            for entry in offer_letters:
                pdf_path = Path(entry.get("path", ""))
                if pdf_path.exists():
                    pdf_path.unlink()
            shared_state["offer_letters"] = []
            try:
                with open(STATE_JSON, "w", encoding="utf-8") as f:
                    json.dump(shared_state, f, indent=2, ensure_ascii=False)
            except Exception as e:
                st.error(f"Could not clear offer letters: {e}")
            st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: ANALYTICS
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "📊 Analytics":
    col_h, col_r = st.columns([6, 1])
    with col_h:
        st.markdown('<div class="page-title">📊 Employee Analytics</div>', unsafe_allow_html=True)
    with col_r:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("↺ Refresh", key="refresh_analytics"):
            st.rerun()

    # ── Session-only history: detect new entries via timestamp ───────────────
    if "analytics_history" not in st.session_state:
        st.session_state.analytics_history = []
    if "analytics_last_ts" not in st.session_state:
        st.session_state.analytics_last_ts = None

    latest_entry = _load_state().get("analytics")
    if latest_entry:
        ts = latest_entry.get("created")
        if ts and ts != st.session_state.analytics_last_ts:
            st.session_state.analytics_history.insert(0, latest_entry)
            st.session_state.analytics_last_ts = ts

    analytics_history = st.session_state.analytics_history

    if not analytics_history:
        st.markdown("""
        <div style="
          display:flex; flex-direction:column; align-items:center;
          justify-content:center; padding:4rem; text-align:center;
        ">
          <div style="font-size:3rem; margin-bottom:1rem;">📊</div>
          <div style="color:#334155; font-size:0.95rem;">
            No analytics yet. Ask the voice agent a data question.
          </div>
        </div>
        """, unsafe_allow_html=True)
    else:
        for idx, entry in enumerate(analytics_history):
            created = entry.get("created", "")[:19].replace("T", " ")
            st.markdown(f'<div style="font-size:0.75rem; color:#475569; margin-bottom:0.25rem;">{"Latest" if idx == 0 else f"#{len(analytics_history) - idx}"} · {created}</div>', unsafe_allow_html=True)

            st.info(entry.get("query", ""))

            st.markdown("""
            <div style="margin-left:1.5rem; border-left:3px solid #e2e8f0; padding-left:1rem;">
              <div style="font-size:0.8rem; font-weight:600; color:#64748b; margin-bottom:0.35rem; text-transform:uppercase; letter-spacing:0.05em;">Analytics Report</div>
              <div style="font-size:0.92rem; color:#ffffff; line-height:1.6;">""" + entry.get("report", "") + """</div>
            </div>
            """, unsafe_allow_html=True)

            rows = entry.get("data", [])
            if rows:
                st.markdown("""
                <div style="margin-left:1.5rem; margin-top:1rem; border-left:3px solid #e2e8f0; padding-left:1rem;">
                  <div style="font-size:0.8rem; font-weight:600; color:#64748b; margin-bottom:0.5rem; text-transform:uppercase; letter-spacing:0.05em;">Query Result</div>
                </div>
                """, unsafe_allow_html=True)
                st.markdown('<div style="margin-left:1.5rem;">', unsafe_allow_html=True)
                st.dataframe(rows, use_container_width=True, hide_index=True)
                st.markdown('</div>', unsafe_allow_html=True)
            else:
                st.markdown('<div style="margin-left:1.5rem;"><span style="font-size:0.82rem; color:#94a3b8;">No rows returned by this query.</span></div>', unsafe_allow_html=True)

            if idx < len(analytics_history) - 1:
                st.divider()

        st.divider()
        if st.button("🗑️ Clear history", key="clear_analytics"):
            st.session_state.analytics_history = []
            st.session_state.analytics_last_ts = None
            analytics_state = _load_state()
            analytics_state["analytics"] = None
            try:
                with open(STATE_JSON, "w", encoding="utf-8") as f:
                    json.dump(analytics_state, f, indent=2, ensure_ascii=False)
            except Exception as e:
                st.error(f"Could not clear analytics: {e}")
            st.rerun()


# ═══════════════════════════════════════════════════════════════════════════════
# PAGE: USER QUERIES
# ═══════════════════════════════════════════════════════════════════════════════
elif page == "💬 User Queries":
    col_h, col_r = st.columns([6, 1])
    with col_h:
        st.markdown('<div class="page-title">💬 User Queries</div>', unsafe_allow_html=True)
        st.markdown("Voice-originated company & HR questions answered by the Doc Q&A agent.")
    with col_r:
        st.markdown("<br>", unsafe_allow_html=True)
        if st.button("↺ Refresh", key="refresh_queries"):
            st.rerun()

    st.divider()

    shared_state  = _load_state()
    user_queries  = shared_state.get("user_queries", [])

    if not user_queries:
        st.markdown("""
        <div style="
          display:flex; flex-direction:column; align-items:center;
          justify-content:center; padding:3rem; text-align:center;
        ">
          <div style="font-size:2.5rem; margin-bottom:0.8rem;">💬</div>
          <div style="color:#334155; font-size:0.9rem;">
            No queries yet. Ask the voice agent about company policies, leave, or benefits.
          </div>
        </div>
        """, unsafe_allow_html=True)
    else:
        for item in reversed(user_queries):
            created = item.get("created", "")[:19].replace("T", " ")
            with st.container(border=True):
                st.markdown(
                    f'<div style="font-weight:600; color:#ffffff !important;">'
                    f'You: {item.get("question", "")}</div>',
                    unsafe_allow_html=True,
                )
                st.markdown(
                    f'<div style="color:#94a3b8; margin-top:0.4rem; line-height:1.6;">'
                    f'Agent: {item.get("answer", "")}</div>',
                    unsafe_allow_html=True,
                )
                st.caption(created)

        st.divider()
        if st.button("🗑️ Clear history", key="clear_queries"):
            shared_state["user_queries"] = []
            try:
                with open(STATE_JSON, "w", encoding="utf-8") as f:
                    json.dump(shared_state, f, indent=2, ensure_ascii=False)
            except Exception as e:
                st.error(f"Could not clear queries: {e}")
            st.rerun()
