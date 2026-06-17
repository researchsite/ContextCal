import streamlit as st
import json
from datetime import datetime, date, timedelta
import pytz

from db.database import (
    init_db, create_session, create_participant,
    get_session, get_participant_by_token, get_participants_by_session,
    submit_response, get_response_stats, get_result,
)
from utils.token_gen import generate_session_id, generate_participant_token
from agents.graph import run_consolidation
from agents.overlap import format_slot_local
from tools.whisper_stt import WHISPER_AVAILABLE

# ── Bootstrap ──────────────────────────────────────────────────────────────────
init_db()
st.set_page_config(page_title="ContextCal", page_icon="📅", layout="wide")

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

html, body, [class*="css"] { font-family: 'Inter', system-ui, sans-serif; }

/* Hide default chrome */
#MainMenu, footer, .stDeployButton { visibility: hidden; }
.block-container { padding-top: 1rem !important; }

/* Primary buttons */
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%) !important;
    border: none !important; border-radius: 10px !important;
    font-weight: 600 !important; letter-spacing: 0.3px !important;
    padding: 0.55rem 1.2rem !important;
    transition: opacity 0.2s ease !important;
}
.stButton > button[kind="primary"]:hover { opacity: 0.88 !important; }

/* Secondary buttons */
.stButton > button:not([kind="primary"]) {
    border-radius: 10px !important; font-weight: 500 !important;
    border: 1px solid #374151 !important;
}

/* Inputs */
.stTextInput > div > div > input,
.stTextArea > div > div > textarea,
.stNumberInput > div > div > input {
    border-radius: 8px !important;
    border: 1px solid #2d3250 !important;
}

/* Tab headers */
.stTabs [data-baseweb="tab-list"] { gap: 6px; border-bottom: 1px solid #1e2130 !important; }
.stTabs [data-baseweb="tab"] {
    border-radius: 8px 8px 0 0 !important; font-weight: 500 !important;
    padding: 8px 18px !important;
}

/* Metric cards */
[data-testid="metric-container"] {
    background: #1e2130; border: 1px solid #2d3250;
    border-radius: 12px; padding: 16px 20px !important;
}

/* Status badges */
.cc-badge {
    display: inline-block; padding: 2px 10px; border-radius: 20px;
    font-size: 11px; font-weight: 600; letter-spacing: 0.5px;
}
.cc-badge-done   { background: #064e3b; color: #34d399; }
.cc-badge-wait   { background: #1c1917; color: #78716c; }
.cc-badge-llm    { background: #2e1065; color: #c4b5fd; }
.cc-badge-python { background: #022c22; color: #6ee7b7; }

/* Section cards */
.cc-section {
    background: #1e2130; border: 1px solid #2d3250;
    border-radius: 14px; padding: 24px; margin-bottom: 16px;
}

/* Slot result cards */
.cc-slot-card {
    background: #0d1117; border: 1px solid #10b981;
    border-radius: 12px; padding: 18px 22px; margin-bottom: 12px;
}
.cc-slot-near {
    background: #0d1117; border: 1px solid #f59e0b;
    border-radius: 12px; padding: 18px 22px; margin-bottom: 12px;
}

/* Link table */
.cc-link-row {
    display: flex; align-items: center; padding: 10px 14px;
    border-bottom: 1px solid #1e2130; gap: 16px;
}
.cc-link-row:last-child { border-bottom: none; }
.cc-link-row a {
    color: #818cf8; text-decoration: none; font-weight: 500;
    padding: 4px 12px; border-radius: 6px; border: 1px solid #3730a3;
    font-size: 13px; transition: background 0.15s;
}
.cc-link-row a:hover { background: #1e1b4b; }
.cc-name { font-weight: 600; min-width: 160px; color: white; }
.cc-token { font-family: monospace; font-size: 11px; color: #4b5563; }

/* Divider */
.cc-divider { border: none; border-top: 1px solid #1e2130; margin: 20px 0; }

/* Step log */
.cc-log-line { font-family: monospace; font-size: 12px; color: #9ca3af; padding: 2px 0; }
.cc-log-ok   { color: #34d399; }
.cc-log-warn { color: #fbbf24; }
.cc-log-err  { color: #f87171; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

# ── Sample data ────────────────────────────────────────────────────────────────
SAMPLE_RESPONSES = [
    {
        "name": "Alice Chen",
        "hint": "San Francisco · PST",
        "text": "I'm free Wednesday morning from 9 to 11 AM Pacific time, and Thursday between 2-4 PM PST. Monday is completely blocked for me.",
    },
    {
        "name": "Raj Sharma",
        "hint": "Mumbai · IST · Hinglish",
        "text": "Wednesday raat ko 9:30 baje se 11:30 baje tak available hun. Thursday bhi chal sakta hai anytime after 7 PM IST.",
    },
    {
        "name": "Sophie Dubois",
        "hint": "Paris · CET · French",
        "text": "Je suis disponible mercredi de 17h à 19h heure de Paris, et jeudi de 15h à 17h également.",
    },
    {
        "name": "James Walker",
        "hint": "New York · EST · Casual",
        "text": "Pretty open this week honestly. Wednesday works well, I can do 11am to 2pm Eastern. Thursday afternoon also good, say 3-5 PM EST. Just avoid Friday, I have a hard stop at noon.",
    },
    {
        "name": "Priya Nair",
        "hint": "Bengaluru · IST · Indian English",
        "text": "Wednesday evening after 9 PM IST I am free, can stretch till midnight if needed. Thursday I have a full day offsite so kindly avoid that day.",
    },
    {
        "name": "Chen Wei",
        "hint": "Shanghai · CST · Chinese (edge case)",
        "text": "我周三下午5点到7点（北京时间）方便，周四上午9点到11点也可以。",
    },
]


# ── Router ─────────────────────────────────────────────────────────────────────
params = st.query_params
token = params.get("token")
view = params.get("view", "admin")
session_param = params.get("session")

if token:
    render_mode = "participant"
elif view == "results" and session_param:
    render_mode = "results"
else:
    render_mode = "admin"


# ══════════════════════════════════════════════════════════════════════════════
# ADMIN VIEW
# ══════════════════════════════════════════════════════════════════════════════
if render_mode == "admin":
    st.markdown("""
    <div style="background:linear-gradient(135deg,#1a1a2e 0%,#16213e 55%,#0f3460 100%);
         border-radius:16px;padding:36px 40px 32px;margin-bottom:24px;
         border:1px solid #2d3250;">
      <div style="display:flex;align-items:center;gap:20px;margin-bottom:12px;">
        <div style="font-size:52px;line-height:1">📅</div>
        <div>
          <div style="font-size:2rem;font-weight:800;color:white;letter-spacing:-0.5px;line-height:1.1">ContextCal</div>
          <div style="font-size:0.95rem;color:rgba(255,255,255,0.55);margin-top:4px;font-weight:400">Agentic Meeting Scheduler</div>
        </div>
      </div>
      <p style="color:rgba(255,255,255,0.75);font-size:0.97rem;margin:0;max-width:680px;line-height:1.6">
        A product company works with diverse customers across timezones — manually sharing calendars
        and hunting for overlap costs <strong style="color:#a5b4fc">hours of back-and-forth</strong>.
        ContextCal replaces that entirely: participants respond in <strong style="color:#a5b4fc">their own language and words</strong>,
        the AI agent parses, normalizes, and finds the slot — zero calendar access required.
      </p>
      <div style="display:flex;gap:12px;margin-top:16px;flex-wrap:wrap">
        <span style="background:rgba(99,102,241,0.15);color:#a5b4fc;padding:4px 14px;border-radius:20px;font-size:12px;border:1px solid rgba(99,102,241,0.3)">🌍 Any Language</span>
        <span style="background:rgba(16,185,129,0.15);color:#6ee7b7;padding:4px 14px;border-radius:20px;font-size:12px;border:1px solid rgba(16,185,129,0.3)">🔒 No Calendar Sharing</span>
        <span style="background:rgba(139,92,246,0.15);color:#c4b5fd;padding:4px 14px;border-radius:20px;font-size:12px;border:1px solid rgba(139,92,246,0.3)">🤖 LangGraph Agent</span>
        <span style="background:rgba(245,158,11,0.15);color:#fcd34d;padding:4px 14px;border-radius:20px;font-size:12px;border:1px solid rgba(245,158,11,0.3)">🎙️ Voice Input</span>
        <span style="background:rgba(59,130,246,0.15);color:#93c5fd;padding:4px 14px;border-radius:20px;font-size:12px;border:1px solid rgba(59,130,246,0.3)">📧 Configurable: Email · Slack · API</span>
      </div>
    </div>
    """, unsafe_allow_html=True)

    tab_create, tab_manage = st.tabs(["Create Meeting", "Manage Sessions"])

    with tab_create:
        st.subheader("Create a New Meeting Request")
        base_url = st.text_input("App Base URL", value="http://localhost:8501", help="Used to generate clickable participant links")
        base_url = base_url.rstrip("/")

        col1, col2 = st.columns(2)

        with col1:
            title = st.text_input("Meeting Title", placeholder="Q3 Planning Sync")
            today = date.today()
            date_start = st.date_input("Date Range Start", value=today + timedelta(days=1))
            date_end = st.date_input("Date Range End", value=today + timedelta(days=7))

        with col2:
            num_participants = st.number_input("Number of Participants", min_value=2, max_value=10, value=6)
            st.markdown("**Participant Names**")
            participant_names = []
            for i in range(int(num_participants)):
                default = SAMPLE_RESPONSES[i]["name"] if i < len(SAMPLE_RESPONSES) else f"Participant {i+1}"
                name = st.text_input(f"Person {i+1}", value=default, key=f"pname_{i}")
                participant_names.append(name)

        st.divider()

        if st.button("Generate Meeting Links", type="primary", use_container_width=True):
            if not title:
                st.error("Please enter a meeting title.")
            elif date_end <= date_start:
                st.error("End date must be after start date.")
            elif not all(participant_names):
                st.error("Please fill in all participant names.")
            else:
                session_id = generate_session_id()
                create_session(session_id, title, date_start.isoformat(), date_end.isoformat(), int(num_participants))

                tokens = {}
                for name in participant_names:
                    pid = generate_session_id()
                    tok = generate_participant_token(session_id, name)
                    create_participant(pid, session_id, name, tok)
                    tokens[name] = tok

                st.session_state["last_session_id"] = session_id
                st.session_state["last_tokens"] = tokens
                st.session_state["last_base_url"] = base_url
                st.session_state["last_session_title"] = title
                st.rerun()

        if st.session_state.get("last_session_id") and st.session_state.get("last_tokens"):
            _sid = st.session_state["last_session_id"]
            _tokens = st.session_state["last_tokens"]
            _burl = st.session_state.get("last_base_url", "http://localhost:8501")
            _title = st.session_state.get("last_session_title", "Meeting")

            results_url = f"{_burl}/?view=results&session={_sid}"
            st.markdown(f"""
            <div class="cc-section" style="border-color:#10b981">
              <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px">
                <div>
                  <div style="font-size:1.1rem;font-weight:700;color:#34d399">✅ Session Created</div>
                  <div style="color:#9ca3af;font-size:0.9rem;margin-top:2px">{_title}</div>
                </div>
                <div style="text-align:right">
                  <div style="font-family:monospace;font-size:11px;color:#6b7280">Session ID</div>
                  <div style="font-family:monospace;font-size:13px;color:#a5b4fc">{_sid}</div>
                </div>
              </div>
              <hr class="cc-divider"/>
              <div style="margin-bottom:8px;font-weight:600;color:white;font-size:0.95rem">
                👥 Participant Links — click to open in a new tab
              </div>
              <div style="background:#0d1117;border-radius:10px;border:1px solid #2d3250;overflow:hidden">
            """, unsafe_allow_html=True)

            rows_html = ""
            for pname, tok in _tokens.items():
                purl = f"{_burl}/?token={tok}"
                rows_html += f"""
                <div style="display:flex;align-items:center;gap:16px;padding:10px 16px;
                            background:#111827;border-bottom:1px solid #1f2937;">
                  <span style="font-weight:600;min-width:160px;color:#e2e8f0;font-size:14px">{pname}</span>
                  <a href="{purl}" target="_blank"
                     style="color:#818cf8;text-decoration:none;font-weight:500;font-size:13px;
                            padding:4px 12px;border-radius:6px;border:1px solid #3730a3;
                            background:#1e1b4b;white-space:nowrap">🔗 Open response page</a>
                  <span style="font-family:monospace;font-size:11px;color:#4b5563">{tok}</span>
                </div>"""
            st.markdown(rows_html + "</div>", unsafe_allow_html=True)

            st.markdown(f"""
              <div style="margin-top:14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
                <a href="{results_url}" target="_blank"
                   style="background:linear-gradient(135deg,#6366f1,#8b5cf6);color:white;
                          text-decoration:none;padding:8px 18px;border-radius:8px;
                          font-weight:600;font-size:0.9rem">
                  📊 Open Results Page
                </a>
                <span style="color:#6b7280;font-size:0.85rem">
                  Go to <strong>Manage Sessions</strong> tab to run consolidation after responses are in.
                </span>
              </div>
            </div>
            """, unsafe_allow_html=True)

    with tab_manage:
        st.subheader("Manage an Existing Session")
        manage_base_url = st.text_input("App Base URL ", value="http://localhost:8501", key="manage_burl", help="Used to generate clickable links")
        manage_base_url = manage_base_url.rstrip("/")
        session_id_input = st.text_input("Enter Session ID", placeholder="Paste session ID here")

        if session_id_input:
            session = get_session(session_id_input)
            if not session:
                st.error("Session not found.")
            else:
                st.markdown(f"**Title:** {session['title']}")
                st.markdown(f"**Date Range:** {session['date_range_start']} → {session['date_range_end']}")
                st.markdown(f"**Status:** `{session['status']}`")

                stats = get_response_stats(session_id_input)
                st.metric("Responses", f"{stats['responded']} / {stats['total']}")

                participants = get_participants_by_session(session_id_input)
                st.markdown("**Participants:**")
                p_html = "<div style='background:#111827;border-radius:10px;border:1px solid #1f2937;overflow:hidden'>"
                for p in participants:
                    badge = "✅" if p["response_text"] else "⏳"
                    label_color = "#34d399" if p["response_text"] else "#6b7280"
                    purl = f"{manage_base_url}/?token={p['token']}"
                    p_html += (
                        f"<div style='display:flex;align-items:center;gap:14px;padding:10px 16px;"
                        f"border-bottom:1px solid #1f2937'>"
                        f"<span style='font-size:16px'>{badge}</span>"
                        f"<span style='font-weight:600;color:#e2e8f0;min-width:150px;font-size:14px'>{p['name']}</span>"
                        f"<a href='{purl}' target='_blank' "
                        f"style='color:#818cf8;text-decoration:none;font-size:13px;padding:3px 10px;"
                        f"border-radius:6px;border:1px solid #3730a3;background:#1e1b4b'>🔗 Open link</a>"
                        f"</div>"
                    )
                p_html += "</div>"
                st.markdown(p_html, unsafe_allow_html=True)

                st.divider()
                col_a, col_b = st.columns(2)

                with col_a:
                    if st.button("Run Consolidation", type="primary", use_container_width=True):
                        responded_participants = [p for p in participants if p["response_text"]]
                        if not responded_participants:
                            st.error("No responses yet.")
                        else:
                            with st.spinner("Running agentic workflow..."):
                                participant_inputs = [
                                    {
                                        "participant_id": p["id"],
                                        "name": p["name"],
                                        "token": p["token"],
                                        "response_text": p["response_text"],
                                    }
                                    for p in responded_participants
                                ]
                                final_state = run_consolidation(
                                    session_id_input,
                                    session["title"],
                                    session["date_range_start"],
                                    session["date_range_end"],
                                    participant_inputs,
                                )

                            if final_state.get("error"):
                                st.error(f"Error: {final_state['error']}")
                            else:
                                st.success("Consolidation complete!")

                            with st.expander("Agent Step Log"):
                                for log in final_state.get("step_log", []):
                                    st.text(log)

                            rurl = f"{manage_base_url}/?view=results&session={session_id_input}"
                            st.markdown(f'<a href="{rurl}" target="_blank">📊 Open Results Page</a>', unsafe_allow_html=True)

                with col_b:
                    if st.button("View Results", use_container_width=True):
                        st.query_params["view"] = "results"
                        st.query_params["session"] = session_id_input
                        st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
# PARTICIPANT VIEW
# ══════════════════════════════════════════════════════════════════════════════
elif render_mode == "participant":
    participant = get_participant_by_token(token)

    if not participant:
        st.error("Invalid or expired link.")
        st.stop()

    session = get_session(participant["session_id"])
    if not session:
        st.error("Session not found.")
        st.stop()

    st.markdown(f"""
    <div style="background:linear-gradient(135deg,#1a1a2e 0%,#0f3460 100%);
         border-radius:14px;padding:28px 32px;margin-bottom:20px;
         border:1px solid #2d3250;">
      <div style="font-size:1.7rem;font-weight:700;color:white;margin-bottom:4px">📅 {session['title']}</div>
      <div style="color:rgba(255,255,255,0.55);font-size:0.9rem">
        Availability window: <strong style="color:#a5b4fc">{session['date_range_start']}</strong>
        to <strong style="color:#a5b4fc">{session['date_range_end']}</strong>
      </div>
      <div style="display:flex;gap:10px;margin-top:14px;flex-wrap:wrap">
        <span style="background:rgba(16,185,129,0.15);color:#6ee7b7;padding:3px 12px;border-radius:20px;font-size:11px;border:1px solid rgba(16,185,129,0.3)">🔒 No calendar access needed</span>
        <span style="background:rgba(99,102,241,0.15);color:#a5b4fc;padding:3px 12px;border-radius:20px;font-size:11px;border:1px solid rgba(99,102,241,0.3)">🌍 Reply in any language</span>
        <span style="background:rgba(245,158,11,0.15);color:#fcd34d;padding:3px 12px;border-radius:20px;font-size:11px;border:1px solid rgba(245,158,11,0.3)">🎙️ Voice input supported</span>
      </div>
    </div>
    """, unsafe_allow_html=True)

    if participant["response_text"]:
        st.markdown(f"""
        <div style="background:#022c22;border:1px solid #10b981;border-radius:12px;padding:18px 22px;margin-bottom:16px">
          <div style="font-weight:700;color:#34d399;margin-bottom:8px">✅ Response recorded — thank you, {participant['name']}!</div>
          <div style="color:#9ca3af;font-size:0.9rem;font-style:italic">"{participant['response_text']}"</div>
        </div>
        """, unsafe_allow_html=True)

        if st.button("Update my response"):
            st.session_state["editing"] = True

        if not st.session_state.get("editing"):
            st.stop()

    st.markdown(f"""
    <div style="margin-bottom:16px">
      <div style="font-size:1.25rem;font-weight:700;color:white;margin-bottom:6px">Hi {participant['name']} 👋</div>
      <div style="color:#9ca3af;font-size:0.95rem;line-height:1.6">
        Tell us when you're available between <strong style="color:#a5b4fc">{session['date_range_start']}</strong>
        and <strong style="color:#a5b4fc">{session['date_range_end']}</strong>.
        Use <strong>your own words</strong> and <strong>your preferred language</strong> —
        mention your timezone and any hard blockers.
      </div>
    </div>
    """, unsafe_allow_html=True)

    # Find matching sample for pre-population
    sample_text = ""
    sample_hint = ""
    for s in SAMPLE_RESPONSES:
        if s["name"].lower() == participant["name"].lower():
            sample_text = s["text"]
            sample_hint = s["hint"]
            break

    if sample_hint:
        st.caption(f"Demo sample loaded: {sample_hint}")

    col_text, col_voice = st.columns([3, 1])

    with col_text:
        response = st.text_area(
            "Your availability",
            value=sample_text,
            height=150,
            placeholder="e.g. 'I'm free Monday 9-11 AM EST and Wednesday afternoon' or in your own language...",
        )

    with col_voice:
        st.markdown("**Or speak it**")
        if WHISPER_AVAILABLE:
            audio = st.audio_input("Record availability")
            if audio:
                from tools.whisper_stt import transcribe_audio
                with st.spinner("Transcribing..."):
                    transcript = transcribe_audio(audio.read())
                st.success(f"Transcribed: {transcript}")
                response = transcript
        else:
            st.info("Voice input: install faster-whisper")

    st.markdown("---")
    st.markdown("**Privacy note:** Only your availability text is stored. No calendar access required.")

    if st.button("Submit Availability", type="primary", use_container_width=True):
        if not response.strip():
            st.error("Please enter your availability before submitting.")
        else:
            submit_response(token, response.strip())
            st.session_state.pop("editing", None)
            st.success("Response submitted! You can close this tab.")
            st.balloons()
            st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
# RESULTS VIEW
# ══════════════════════════════════════════════════════════════════════════════
elif render_mode == "results":
    session = get_session(session_param)

    if not session:
        st.error("Session not found.")
        st.stop()

    result = get_result(session_param)
    participants = get_participants_by_session(session_param)
    stats = get_response_stats(session_param)
    pct = int(stats['responded'] / max(stats['total'], 1) * 100)
    bar_color = "#10b981" if pct == 100 else "#f59e0b"

    st.markdown(f"""
    <div style="background:linear-gradient(135deg,#1a1a2e 0%,#0f3460 100%);
         border-radius:14px;padding:28px 32px;margin-bottom:20px;border:1px solid #2d3250;">
      <div style="font-size:1.7rem;font-weight:700;color:white;margin-bottom:4px">📊 {session['title']}</div>
      <div style="color:rgba(255,255,255,0.55);font-size:0.9rem;margin-bottom:16px">
        {session['date_range_start']} → {session['date_range_end']}
      </div>
      <div style="display:flex;align-items:center;gap:14px">
        <div style="flex:1;background:#1e2130;border-radius:8px;height:8px;overflow:hidden">
          <div style="width:{pct}%;background:{bar_color};height:100%;border-radius:8px;transition:width 0.4s"></div>
        </div>
        <div style="color:{bar_color};font-weight:700;font-size:0.95rem;white-space:nowrap">
          {stats['responded']} / {stats['total']} responded
        </div>
      </div>
    </div>
    """, unsafe_allow_html=True)

    if not result:
        st.warning("Consolidation not run yet. Go to the Admin tab and click 'Run Consolidation'.")
        if st.button("Back to Admin"):
            st.query_params.clear()
            st.rerun()
        st.stop()

    overlap_slots = json.loads(result["overlap_slots"] or "[]")
    near_miss_slots = json.loads(result["near_miss_slots"] or "[]")
    summary = result.get("summary", "")
    ical_content = result.get("ical_content", "")

    # ── Summary ────────────────────────────────────────────────────────────────
    if summary:
        st.subheader("AI Summary")
        st.info(summary)

    st.divider()

    # ── Overlap slots ──────────────────────────────────────────────────────────
    if overlap_slots:
        st.subheader("✅ Full Overlap Slots")
        st.caption("All participants are available during these times")

        for i, slot in enumerate(overlap_slots):
            with st.container(border=True):
                col1, col2, col3 = st.columns([2, 1, 1])
                with col1:
                    utc_str = format_slot_local(slot, "UTC")
                    st.markdown(f"**Slot {i+1}:** {utc_str}")
                    pst_str = format_slot_local(slot, "America/Los_Angeles")
                    ist_str = format_slot_local(slot, "Asia/Kolkata")
                    cet_str = format_slot_local(slot, "Europe/Paris")
                    st.caption(f"PST: {pst_str.split('(')[0].strip()}")
                    st.caption(f"IST: {ist_str.split('(')[0].strip()}")
                    st.caption(f"CET: {cet_str.split('(')[0].strip()}")
                with col2:
                    st.metric("Duration", f"{slot['duration_minutes']} min")
                    st.metric("Coverage", f"{slot['coverage_pct']}%")
                with col3:
                    st.markdown("**Participants**")
                    for name in slot["participants_covered"]:
                        st.markdown(f"✓ {name}")

    elif near_miss_slots:
        st.subheader("⚠️ Best Partial Overlap")
        st.warning("No time works for ALL participants. Best slots below:")

        for i, slot in enumerate(near_miss_slots):
            with st.container(border=True):
                col1, col2, col3 = st.columns([2, 1, 1])
                with col1:
                    utc_str = format_slot_local(slot, "UTC")
                    st.markdown(f"**Slot {i+1}:** {utc_str}")
                    pst_str = format_slot_local(slot, "America/Los_Angeles")
                    ist_str = format_slot_local(slot, "Asia/Kolkata")
                    st.caption(f"PST: {pst_str.split('(')[0].strip()}")
                    st.caption(f"IST: {ist_str.split('(')[0].strip()}")
                with col2:
                    n = slot.get("coverage_count", 0)
                    total = len(participants)
                    st.metric("Coverage", f"{n}/{total}")
                    st.metric("Duration", f"{slot['duration_minutes']} min")
                with col3:
                    st.markdown("**Available**")
                    for name in slot.get("participants_covered", []):
                        st.markdown(f"✓ {name}")
                    if slot.get("missing_participants"):
                        st.markdown("**Missing**")
                        for name in slot["missing_participants"]:
                            st.markdown(f"✗ {name}")
    else:
        st.error("No overlapping slots found for any participants.")

    st.divider()

    # ── Parsed JSON detail ─────────────────────────────────────────────────────
    st.subheader("Participant Parsed Responses")
    for p in participants:
        if p.get("parsed_json"):
            with st.expander(f"{p['name']} — parsed availability"):
                col_raw, col_parsed = st.columns(2)
                with col_raw:
                    st.markdown("**Original response:**")
                    st.text(p.get("response_text", ""))
                with col_parsed:
                    st.markdown("**Extracted (JSON):**")
                    st.json(json.loads(p["parsed_json"]))

    st.divider()

    # ── iCal download ──────────────────────────────────────────────────────────
    if ical_content and (overlap_slots or near_miss_slots):
        st.subheader("Download Calendar Invite")
        slots_to_use = overlap_slots or near_miss_slots
        best = slots_to_use[0]
        st.caption(
            f"iCal generated for best slot: "
            f"{format_slot_local(best, 'UTC')}"
        )
        st.download_button(
            label="⬇ Download .ics (iCal)",
            data=ical_content,
            file_name=f"{session['title'].replace(' ', '_')}.ics",
            mime="text/calendar",
            use_container_width=True,
            type="primary",
        )

    # ── Back button ────────────────────────────────────────────────────────────
    if st.button("Back to Admin"):
        st.query_params.clear()
        st.rerun()
