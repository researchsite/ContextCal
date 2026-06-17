import json
from typing import TypedDict, List, Optional, Annotated
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from agents.parser import parse_availability
from agents.normalizer import normalize_all_participants
from agents.overlap import compute_overlap
from agents.summarizer import generate_summary
from tools.ical_generator import generate_ical
from db.database import save_parsed_json, save_result
from utils.token_gen import generate_result_id


# ── State ──────────────────────────────────────────────────────────────────────

class ParticipantInput(TypedDict):
    participant_id: str
    name: str
    token: str
    response_text: str


class AgentState(TypedDict):
    session_id: str
    title: str
    date_range_start: str
    date_range_end: str
    participants: List[ParticipantInput]
    parsed_participants: Optional[List[dict]]
    normalized_participants: Optional[List[dict]]
    overlap_result: Optional[dict]
    summary: Optional[str]
    ical_content: Optional[str]
    has_full_overlap: bool
    error: Optional[str]
    step_log: List[str]


# ── Nodes ──────────────────────────────────────────────────────────────────────

def parse_node(state: AgentState) -> AgentState:
    logs = state.get("step_log", [])
    logs.append("Parsing participant responses with LLM...")
    parsed = []
    errors = []

    for p in state["participants"]:
        if not p.get("response_text"):
            continue
        try:
            result = parse_availability(
                p["response_text"],
                state["date_range_start"],
                state["date_range_end"],
            )
            save_parsed_json(p["token"], result)
            parsed.append({
                "participant_id": p["participant_id"],
                "name": p["name"],
                "token": p["token"],
                "parsed": result,
            })
            logs.append(f"  ✓ Parsed: {p['name']}")
        except Exception as e:
            errors.append(f"  ✗ Failed to parse {p['name']}: {e}")
            logs.append(f"  ✗ Parse error for {p['name']}: {e}")

    if not parsed:
        return {**state, "error": "No responses could be parsed.", "step_log": logs}

    return {**state, "parsed_participants": parsed, "step_log": logs}


def normalize_node(state: AgentState) -> AgentState:
    logs = state.get("step_log", [])
    logs.append("Normalizing timezones to UTC...")
    try:
        normalized = normalize_all_participants(
            state["parsed_participants"],
            state["date_range_start"],
            state["date_range_end"],
        )
        logs.append(f"  ✓ Normalized {len(normalized)} participants")
        return {**state, "normalized_participants": normalized, "step_log": logs}
    except Exception as e:
        return {**state, "error": f"Normalization failed: {e}", "step_log": logs}


def overlap_node(state: AgentState) -> AgentState:
    logs = state.get("step_log", [])
    logs.append("Computing availability overlap (deterministic math)...")
    try:
        result = compute_overlap(state["normalized_participants"])
        has_full = result.get("full_overlap", False)
        if has_full:
            logs.append(f"  ✓ Full overlap found: {len(result['overlap_slots'])} slot(s)")
        else:
            max_cov = result.get("max_coverage", 0)
            n = result.get("total_participants", 0)
            logs.append(f"  ⚠ No full overlap. Best: {max_cov}/{n} participants")
        return {**state, "overlap_result": result, "has_full_overlap": has_full, "step_log": logs}
    except Exception as e:
        return {**state, "error": f"Overlap computation failed: {e}", "step_log": logs}


def summarize_node(state: AgentState) -> AgentState:
    logs = state.get("step_log", [])
    logs.append("Generating human-friendly summary with LLM...")
    try:
        summary = generate_summary(
            state["title"],
            state["overlap_result"],
            state["normalized_participants"],
        )
        logs.append("  ✓ Summary generated")
        return {**state, "summary": summary, "step_log": logs}
    except Exception as e:
        return {**state, "error": f"Summary generation failed: {e}", "step_log": logs}


def ical_node(state: AgentState) -> AgentState:
    logs = state.get("step_log", [])
    logs.append("Generating iCal (.ics) file...")
    try:
        slots = state["overlap_result"].get("overlap_slots") or state["overlap_result"].get("near_miss_slots", [])
        if not slots:
            logs.append("  ⚠ No slots to generate iCal for")
            return {**state, "step_log": logs}

        best_slot = slots[0]
        names = [p["name"] for p in state["normalized_participants"]]
        ical = generate_ical(
            title=state["title"],
            start_utc=best_slot["start_utc"],
            end_utc=best_slot["end_utc"],
            attendees=names,
            description=state.get("summary", ""),
        )
        logs.append("  ✓ iCal generated")

        result_id = generate_result_id()
        save_result(
            result_id,
            state["session_id"],
            state["overlap_result"].get("overlap_slots", []),
            state["overlap_result"].get("near_miss_slots", []),
            state.get("summary", ""),
            ical,
        )
        logs.append("  ✓ Results saved to database")
        return {**state, "ical_content": ical, "step_log": logs}
    except Exception as e:
        return {**state, "error": f"iCal generation failed: {e}", "step_log": logs}


def error_node(state: AgentState) -> AgentState:
    logs = state.get("step_log", [])
    logs.append(f"  ERROR: {state.get('error', 'Unknown error')}")
    return {**state, "step_log": logs}


# ── Routing ────────────────────────────────────────────────────────────────────

def route_after_parse(state: AgentState) -> str:
    return "error" if state.get("error") else "normalize"


def route_after_normalize(state: AgentState) -> str:
    return "error" if state.get("error") else "overlap"


def route_after_overlap(state: AgentState) -> str:
    return "error" if state.get("error") else "summarize"


def route_after_summarize(state: AgentState) -> str:
    return "error" if state.get("error") else "ical"


# ── Graph ──────────────────────────────────────────────────────────────────────

def build_graph():
    graph = StateGraph(AgentState)

    graph.add_node("parse", parse_node)
    graph.add_node("normalize", normalize_node)
    graph.add_node("overlap", overlap_node)
    graph.add_node("summarize", summarize_node)
    graph.add_node("ical", ical_node)
    graph.add_node("error", error_node)

    graph.set_entry_point("parse")

    graph.add_conditional_edges("parse", route_after_parse, {"normalize": "normalize", "error": "error"})
    graph.add_conditional_edges("normalize", route_after_normalize, {"overlap": "overlap", "error": "error"})
    graph.add_conditional_edges("overlap", route_after_overlap, {"summarize": "summarize", "error": "error"})
    graph.add_conditional_edges("summarize", route_after_summarize, {"ical": "ical", "error": "error"})

    graph.add_edge("ical", END)
    graph.add_edge("error", END)

    checkpointer = MemorySaver()
    return graph.compile(checkpointer=checkpointer)


GRAPH = build_graph()


def run_consolidation(session_id: str, title: str, date_start: str, date_end: str, participants: list) -> AgentState:
    initial_state: AgentState = {
        "session_id": session_id,
        "title": title,
        "date_range_start": date_start,
        "date_range_end": date_end,
        "participants": participants,
        "parsed_participants": None,
        "normalized_participants": None,
        "overlap_result": None,
        "summary": None,
        "ical_content": None,
        "has_full_overlap": False,
        "error": None,
        "step_log": [],
    }
    config = {"configurable": {"thread_id": session_id}}
    final_state = GRAPH.invoke(initial_state, config=config)
    return final_state
