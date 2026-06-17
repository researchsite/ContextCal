from datetime import datetime
from icalendar import Calendar, Event, vText
import pytz


def generate_ical(title: str, start_utc: str, end_utc: str, attendees: list, description: str = "") -> str:
    cal = Calendar()
    cal.add("prodid", "-//ContextCal//Agentic Meeting Scheduler//EN")
    cal.add("version", "2.0")
    cal.add("calscale", "GREGORIAN")
    cal.add("method", "REQUEST")

    event = Event()
    event.add("summary", title)
    event.add("description", description)

    start = datetime.fromisoformat(start_utc).astimezone(pytz.UTC)
    end = datetime.fromisoformat(end_utc).astimezone(pytz.UTC)
    event.add("dtstart", start)
    event.add("dtend", end)
    event.add("dtstamp", datetime.now(pytz.UTC))

    event["uid"] = f"{start.strftime('%Y%m%dT%H%M%SZ')}-contextcal@agent"

    for name in attendees:
        event.add("attendee", vText(f"CN={name}:MAILTO:unknown@contextcal.ai"))

    cal.add_component(event)
    return cal.to_ical().decode("utf-8")
