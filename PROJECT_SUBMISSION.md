# ContextCal — Agentic Meeting Scheduler
## Project Submission

---

## The Primer

My agent helps a **meeting organizer** schedule a multi-party meeting in a **Streamlit web app**, replacing the 2–3 hours of back-and-forth emails and manual timezone math it takes to find a common slot today across people who speak different languages and work in different time zones. It parses free-text availability responses in any language, normalizes timezones, and computes meeting overlap on its own using **4 tools** (LLM parser, timezone normalizer, interval overlap engine, iCal generator), hands off to a human **when the organizer reviews the best slots before downloading the calendar invite**, and I'll know it works when an organizer can go from "need to schedule a 5-person cross-timezone meeting" to a downloadable `.ics` file in **under 5 minutes**, with participants responding in their own language, **8 times out of 10**.

---

## The Framework

| Field | Answer |
|---|---|
| **Agent goal** | Find the earliest overlapping meeting slot across N participants who reply in free-text, in any language, without sharing their calendars. |
| **Where do people use it?** | Streamlit web app (single-page, query-param routed). Organizer uses the admin page; each participant gets a unique token link that opens their personal response page in a new tab. |
| **What steps does it take, in order?** | 1. Organizer creates session → N unique token links generated and stored in SQLite. 2. Each participant opens their link, types (or speaks) their availability in any language. 3. LangGraph node: LLM parses each response into structured JSON (timezone, windows, constraints, flexibility). 4. LangGraph node: Python normalizes all windows to UTC using `zoneinfo`. 5. LangGraph node: Deterministic interval math finds the overlapping slots. 6. LangGraph node: LLM drafts a human-friendly summary. 7. LangGraph node: iCal `.ics` file generated for the best slot. 8. Organizer reviews results and downloads the invite. |
| **What can it actually do?** | READ: parse free-text availability (LLM — Llama 3.3 70B via Nebius), list session participants, check response status. WRITE: store responses in SQLite, save parsed JSON per participant, save consolidated result, generate `.ics` calendar file. VOICE: transcribe spoken availability via faster-whisper (local, no API). |
| **What does it remember?** | Session state persists across requests in SQLite: session metadata (title, date range), each participant's raw response + parsed JSON, and the final consolidated result with overlap slots, summary, and iCal content. Nothing is held only in memory — a page refresh loses nothing. |
| **What should it never do?** | Never send emails or calendar invites autonomously — the organizer always initiates the send. Never access participants' actual calendar systems. Never expose one participant's response to another participant. Never delete session data automatically. |
| **Human-in-the-loop** | Two explicit handoffs: (1) Organizer manually triggers consolidation after deciding enough responses are in — the agent does not auto-run. (2) Organizer reviews the overlap result and slot before downloading the `.ics` — the invite is never generated without human initiation. |
| **What happens when something breaks?** | LLM parse failure for one participant → that participant is skipped, logged in the step log, and consolidation continues with remaining responses. No overlap found → near-miss slots are surfaced showing exactly who is missing from each slot, and the organizer decides whether to proceed or ask missing participants to flex. LangGraph routes parse errors to an `error` node that logs and exits gracefully without crashing the UI. |
| **How do you know it worked?** | An organizer creates a 6-person session, all 6 respond in different languages (English, Hinglish, French, Chinese), and the agent produces a valid downloadable `.ics` file covering the correct overlap slot in under 5 minutes — verified by confirming the slot matches manual UTC timezone math. |

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   Streamlit App                      │
│  Admin Page  │  Participant Page  │  Results Page    │
│  (create)    │  (?token=xxx)      │  (?view=results) │
└──────────────┬─────────────────────────────────────-─┘
               │
               ▼
        ┌─────────────┐
        │   SQLite DB │  sessions / participants / results
        └──────┬──────┘
               │
               ▼
     ┌─────────────────────┐
     │   LangGraph Agent   │
     │                     │
     │  parse ──────────▶ normalize ──────▶ overlap
     │  (LLM)   (Python/zoneinfo)  (Python/interval math)
     │                                        │
     │                               summarize ──▶ ical
     │                               (LLM)        (icalendar lib)
     │                                              │
     │                                          [END / error]
     └─────────────────────────────────────────────┘
               │
               ▼
     ┌─────────────────────┐
     │   Nebius AI (LLM)   │
     │  meta-llama/         │
     │  Llama-3.3-70B       │  Parse + Summarize nodes
     └─────────────────────┘
```

---

## Key Design Decisions

### 1. LLM for parsing, Python for math
The LLM extracts intent ("Wednesday morning IST", "après 17h Paris") into structured JSON. A separate deterministic Python layer converts everything to UTC and computes interval intersections. LLMs are not used for time math — they hallucinate it.

### 2. No calendar OAuth
Participants respond in plain text. No Google Calendar, no Outlook, no permissions. This is the core privacy proposition: only availability *text* is stored, never calendar data.

### 3. LangGraph for state machine, not just LLM chaining
The agent uses LangGraph to manage a typed state object across 5 sequential nodes with conditional routing. If a node fails, the graph routes to an `error` node rather than crashing. The `MemorySaver` checkpointer means each session run is recoverable.

### 4. Multilingual by default
The LLM parser handles any language without a translation step. Tested with: English (formal), English (casual), Hinglish, French, Chinese (Mandarin), Indian English.

### 5. Blind privacy
Participants see only their own response page (token-scoped). They cannot see other participants' responses. The organizer sees parsed JSONs but only on the results page after consolidation.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Streamlit 1.58 (single-page, query-param routing) |
| Agent framework | LangGraph 1.2 (state machine with MemorySaver checkpointing) |
| LLM (parse + summary) | Llama-3.3-70B-Instruct via Nebius AI Studio |
| Voice input | faster-whisper (local, model: base, CPU) |
| Timezone math | Python `pytz` + `datetime` (deterministic, no LLM) |
| Calendar output | `icalendar` library (RFC 5545 compliant `.ics`) |
| Persistence | SQLite (file-based, zero-infra) |
| Package manager | `uv` (Python 3.12) |

---

## Running the Project

```bash
# 1. Add Nebius API key to .env
# NEBIUS_API_KEY=your_key_here

# 2. Launch
.venv\Scripts\python.exe -m streamlit run app.py

# 3. Open http://localhost:8501
```

**Demo script (5 minutes):**
1. Admin tab → fill title + dates → Generate Meeting Links
2. Click each participant link (opens new tab) → sample text pre-filled → Submit
3. Manage Sessions tab → paste session ID → Run Consolidation → watch step log
4. Click "Open Results Page" → view overlap matrix in PST/IST/CET → download `.ics`

---

## Sample Data

Six pre-populated participant responses designed to produce a Wednesday overlap:

| Participant | Language | Timezone | Availability |
|---|---|---|---|
| Alice Chen | English | PST (UTC-7) | Wed 9–11 AM, Thu 2–4 PM |
| Raj Sharma | Hinglish | IST (UTC+5:30) | Wed 9:30–11:30 PM, Thu after 7 PM |
| Sophie Dubois | French | CET (UTC+1) | Wed 17:00–19:00, Thu 15:00–17:00 |
| James Walker | Casual English | EST (UTC-5) | Wed 11 AM–2 PM, Thu 3–5 PM |
| Priya Nair | Indian English | IST (UTC+5:30) | Wed after 9 PM, Thu blocked |
| Chen Wei | Chinese (Mandarin) | CST (UTC+8) | Wed 17:00–19:00 BJT, Thu 9–11 AM |

**Expected result:** Wednesday 16:00–18:00 UTC covers 5/6 participants. Chen Wei is the edge case (his Wed slot is 09:00–11:00 UTC — no overlap), demonstrating the near-miss path.
