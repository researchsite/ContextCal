from datetime import datetime, date, timedelta
from typing import List, Dict, Any
import pytz


WEEKDAY_MAP = {
    "monday": 0, "tuesday": 1, "wednesday": 2,
    "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
}


def _resolve_day(day_str: str, date_range_start: str, date_range_end: str) -> List[date]:
    """Resolve 'Monday' or '2026-06-16' to a list of actual dates within the range."""
    start = datetime.strptime(date_range_start, "%Y-%m-%d").date()
    end = datetime.strptime(date_range_end, "%Y-%m-%d").date()

    # Try parsing as exact date first
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            d = datetime.strptime(day_str, fmt).date()
            if start <= d <= end:
                return [d]
            return []
        except ValueError:
            pass

    # Try weekday name
    clean = day_str.strip().lower()
    if clean in WEEKDAY_MAP:
        target_weekday = WEEKDAY_MAP[clean]
        results = []
        current = start
        while current <= end:
            if current.weekday() == target_weekday:
                results.append(current)
            current += timedelta(days=1)
        return results

    return []


def normalize_to_utc(parsed_json: dict, date_range_start: str, date_range_end: str) -> List[Dict[str, Any]]:
    """Convert a participant's parsed availability to UTC intervals."""
    tz_str = parsed_json.get("timezone", "UTC")
    try:
        tz = pytz.timezone(tz_str)
    except pytz.UnknownTimeZoneError:
        tz = pytz.UTC

    utc_windows = []

    for window in parsed_json.get("available_windows", []):
        day_str = window.get("day", "")
        start_str = window.get("start", "09:00")
        end_str = window.get("end", "17:00")

        dates = _resolve_day(day_str, date_range_start, date_range_end)

        for d in dates:
            try:
                start_h, start_m = map(int, start_str.split(":"))
                end_h, end_m = map(int, end_str.split(":"))

                local_start = tz.localize(datetime(d.year, d.month, d.day, start_h, start_m))
                local_end = tz.localize(datetime(d.year, d.month, d.day, end_h, end_m))

                # Handle overnight windows
                if local_end <= local_start:
                    local_end = local_end + timedelta(days=1)

                utc_windows.append({
                    "date": d.isoformat(),
                    "start_utc": local_start.astimezone(pytz.UTC).isoformat(),
                    "end_utc": local_end.astimezone(pytz.UTC).isoformat(),
                    "original_tz": tz_str,
                    "notes": window.get("notes", ""),
                })
            except Exception:
                continue

    return utc_windows


def normalize_all_participants(participants_parsed: List[Dict], date_range_start: str, date_range_end: str) -> List[Dict]:
    """Normalize all participants' availability to UTC."""
    result = []
    for p in participants_parsed:
        utc_windows = normalize_to_utc(p["parsed"], date_range_start, date_range_end)
        result.append({
            "participant_id": p["participant_id"],
            "name": p["name"],
            "flexible": p["parsed"].get("flexible", False),
            "flex_note": p["parsed"].get("flex_note", ""),
            "hard_constraints": p["parsed"].get("hard_constraints", []),
            "soft_preferences": p["parsed"].get("soft_preferences", []),
            "utc_windows": utc_windows,
        })
    return result
