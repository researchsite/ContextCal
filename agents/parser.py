import os
import json
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(
    api_key=os.getenv("NEBIUS_API_KEY"),
    base_url=os.getenv("NEBIUS_BASE_URL", "https://api.studio.nebius.ai/v1/"),
)
PARSE_MODEL = os.getenv("NEBIUS_PARSE_MODEL", "Qwen/Qwen2.5-72B-Instruct")

PARSE_SYSTEM_PROMPT = """You are a multilingual calendar assistant.
Extract availability from free-form text in ANY language.
Always respond in valid JSON only — no explanation, no markdown fences.

Output this exact schema:
{
  "name": "participant name if mentioned, else null",
  "timezone": "IANA timezone string (e.g. Asia/Kolkata, America/Los_Angeles, Europe/Paris, Asia/Shanghai)",
  "timezone_confidence": "high|medium|low",
  "available_windows": [
    {
      "day": "YYYY-MM-DD or weekday name like Monday",
      "start": "HH:MM (24h, in their local timezone)",
      "end": "HH:MM (24h, in their local timezone)",
      "notes": "any caveats"
    }
  ],
  "hard_constraints": ["list of absolute blockers"],
  "soft_preferences": ["list of preferences, not hard blocks"],
  "flexible": true/false,
  "flex_note": "if flexible=true, what they said about rescheduling"
}

Rules:
- Infer timezone from city/country mentions or explicit timezone labels (IST, PST, CET, CST etc.)
- IST = Asia/Kolkata, PST = America/Los_Angeles, CET = Europe/Paris, CST = Asia/Shanghai, EST = America/New_York
- If no timezone mentioned, set timezone_confidence to low and guess from language/context
- For vague statements like 'morning', use 09:00-12:00. 'Afternoon' = 13:00-17:00. 'Evening' = 17:00-21:00.
- If person says 'flexible' or 'can reschedule', set flexible=true
- Parse all non-English text — Hindi, French, Chinese, Spanish, etc."""


def parse_availability(response_text: str, date_range_start: str, date_range_end: str) -> dict:
    user_prompt = f"""Date range for this meeting: {date_range_start} to {date_range_end}

Participant's response:
\"\"\"{response_text}\"\"\"

Extract their availability. Return JSON only."""

    completion = client.chat.completions.create(
        model=PARSE_MODEL,
        messages=[
            {"role": "system", "content": PARSE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.1,
        max_tokens=1024,
    )

    raw = completion.choices[0].message.content or ""
    raw = raw.strip()

    # Strip <think>...</think> blocks (Qwen3 / DeepSeek thinking models)
    if "<think>" in raw and "</think>" in raw:
        raw = raw.split("</think>", 1)[-1].strip()

    # Strip markdown fences
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    return json.loads(raw)
