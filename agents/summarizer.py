import os
import json
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(
    api_key=os.getenv("NEBIUS_API_KEY"),
    base_url=os.getenv("NEBIUS_BASE_URL", "https://api.studio.nebius.ai/v1/"),
)
SUMMARY_MODEL = os.getenv("NEBIUS_SUMMARY_MODEL", "meta-llama/Meta-Llama-3.1-70B-Instruct")


def generate_summary(
    title: str,
    overlap_result: dict,
    participants: list,
) -> str:
    participant_names = [p["name"] for p in participants]
    has_overlap = overlap_result.get("full_overlap", False)
    n = overlap_result.get("total_participants", len(participants))

    if has_overlap:
        slots = overlap_result.get("overlap_slots", [])
        slots_text = json.dumps(slots[:3], indent=2)
        prompt = f"""You are a professional meeting coordinator.
A meeting titled "{title}" was requested for {n} participants: {', '.join(participant_names)}.

All participants are available during these UTC time slots:
{slots_text}

Write a friendly, concise summary (3-5 sentences) announcing the best meeting slots.
Mention the participants, the top slot, and that iCal invites are ready.
Do not mention UTC — describe the slots naturally."""
    else:
        near_miss = overlap_result.get("near_miss_slots", [])
        max_cov = overlap_result.get("max_coverage", 0)
        slots_text = json.dumps(near_miss[:3], indent=2)
        prompt = f"""You are a professional meeting coordinator.
A meeting titled "{title}" was requested for {n} participants: {', '.join(participant_names)}.

No time slot works for ALL participants. The best overlap covers {max_cov} out of {n}:
{slots_text}

Write a friendly summary (3-5 sentences) explaining:
1. No perfect slot was found
2. The best partial slot(s) and who's missing
3. Suggest the organizer either proceeds with available participants or asks missing ones to flex
Keep it professional and constructive."""

    completion = client.chat.completions.create(
        model=SUMMARY_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        max_tokens=512,
    )
    return completion.choices[0].message.content.strip()
