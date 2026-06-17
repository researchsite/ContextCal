from datetime import datetime
from typing import List, Dict, Any, Tuple
import pytz


def _parse_dt(iso_str: str) -> datetime:
    return datetime.fromisoformat(iso_str).astimezone(pytz.UTC)


def _intervals_overlap(a_start, a_end, b_start, b_end) -> Tuple[datetime, datetime] | None:
    start = max(a_start, b_start)
    end = min(a_end, b_end)
    if start < end:
        return (start, end)
    return None


def compute_overlap(normalized_participants: List[Dict]) -> Dict[str, Any]:
    """
    Pure Python deterministic overlap computation.
    Returns best slots sorted by number of participants covered.
    """
    if not normalized_participants:
        return {"overlap_slots": [], "near_miss_slots": [], "total_participants": 0}

    n = len(normalized_participants)

    # Build a flat list of all windows with participant index
    all_windows = []
    for i, p in enumerate(normalized_participants):
        for w in p["utc_windows"]:
            all_windows.append({
                "participant_idx": i,
                "participant_name": p["name"],
                "start": _parse_dt(w["start_utc"]),
                "end": _parse_dt(w["end_utc"]),
                "original_tz": w["original_tz"],
                "date": w["date"],
            })

    # Find all pairwise and N-way overlaps by checking every combination
    # Use an event-sweep approach: for each unique pair of windows, find overlap
    # then grow to N-way by intersecting additional participants

    # Group windows by participant
    by_participant = [[] for _ in range(n)]
    for w in all_windows:
        by_participant[w["participant_idx"]].append(w)

    # Start with participant 0's windows and progressively intersect
    def intersect_with_participant(current_slots, participant_windows):
        """Intersect a list of (start, end, names) with a participant's windows."""
        result = []
        for slot_start, slot_end, names in current_slots:
            for pw in participant_windows:
                overlap = _intervals_overlap(slot_start, slot_end, pw["start"], pw["end"])
                if overlap:
                    result.append((overlap[0], overlap[1], names | {pw["participant_name"]}))
        return result

    # Initialize with first participant's windows
    current = [(w["start"], w["end"], {w["participant_name"]}) for w in by_participant[0]]

    # Track slots at each coverage level
    best_slots = []
    coverage_slots = {n: []}  # slots covering all n participants

    for i in range(1, n):
        if by_participant[i]:
            next_slots = intersect_with_participant(current, by_participant[i])
            if next_slots:
                current = next_slots
            # else current stays as is (this participant may not overlap)
        # Save coverage at this level
        if current:
            coverage_slots[i + 1] = list(current)

    # Find maximum coverage
    for coverage in range(n, 0, -1):
        if coverage in coverage_slots and coverage_slots[coverage]:
            slots = coverage_slots[coverage]
            # Deduplicate by merging identical time ranges
            seen = set()
            unique_slots = []
            for s, e, names in slots:
                key = (s.isoformat(), e.isoformat())
                if key not in seen:
                    seen.add(key)
                    duration_min = int((e - s).total_seconds() / 60)
                    unique_slots.append({
                        "start_utc": s.isoformat(),
                        "end_utc": e.isoformat(),
                        "duration_minutes": duration_min,
                        "participants_covered": sorted(list(names)),
                        "coverage_count": len(names),
                        "coverage_pct": round(len(names) / n * 100),
                    })

            # Sort by coverage count desc, then duration desc
            unique_slots.sort(key=lambda x: (-x["coverage_count"], -x["duration_minutes"]))

            if coverage == n:
                return {
                    "overlap_slots": unique_slots[:5],
                    "near_miss_slots": [],
                    "total_participants": n,
                    "full_overlap": True,
                }
            else:
                # Best coverage is < n: these are near-miss
                # Also compute who is missing
                all_names = {p["name"] for p in normalized_participants}
                for slot in unique_slots:
                    slot["missing_participants"] = sorted(
                        list(all_names - set(slot["participants_covered"]))
                    )

                return {
                    "overlap_slots": [],
                    "near_miss_slots": unique_slots[:5],
                    "total_participants": n,
                    "full_overlap": False,
                    "max_coverage": coverage,
                }

    return {
        "overlap_slots": [],
        "near_miss_slots": [],
        "total_participants": n,
        "full_overlap": False,
        "max_coverage": 0,
    }


def format_slot_local(slot: Dict, target_tz: str = "UTC") -> str:
    """Format a UTC slot into a local time string for display."""
    try:
        tz = pytz.timezone(target_tz)
        start = datetime.fromisoformat(slot["start_utc"]).astimezone(tz)
        end = datetime.fromisoformat(slot["end_utc"]).astimezone(tz)
        return f"{start.strftime('%A %b %d, %I:%M %p')} – {end.strftime('%I:%M %p')} ({target_tz})"
    except Exception:
        return slot["start_utc"]
