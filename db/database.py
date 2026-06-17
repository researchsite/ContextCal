import sqlite3
import json
import os
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()
DB_PATH = os.getenv("DB_PATH", "contextcal.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            date_range_start TEXT NOT NULL,
            date_range_end TEXT NOT NULL,
            num_participants INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
        );

        CREATE TABLE IF NOT EXISTS participants (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            name TEXT NOT NULL,
            token TEXT UNIQUE NOT NULL,
            response_text TEXT,
            parsed_json TEXT,
            submitted_at TEXT,
            FOREIGN KEY (session_id) REFERENCES sessions(id)
        );

        CREATE TABLE IF NOT EXISTS results (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            overlap_slots TEXT,
            near_miss_slots TEXT,
            summary TEXT,
            ical_content TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (session_id) REFERENCES sessions(id)
        );
    """)
    conn.commit()
    conn.close()


def create_session(session_id, title, date_start, date_end, num_participants):
    conn = get_conn()
    conn.execute(
        "INSERT INTO sessions (id, title, date_range_start, date_range_end, num_participants, created_at, status) "
        "VALUES (?, ?, ?, ?, ?, ?, 'open')",
        (session_id, title, date_start, date_end, num_participants, datetime.utcnow().isoformat())
    )
    conn.commit()
    conn.close()


def create_participant(participant_id, session_id, name, token):
    conn = get_conn()
    conn.execute(
        "INSERT INTO participants (id, session_id, name, token) VALUES (?, ?, ?, ?)",
        (participant_id, session_id, name, token)
    )
    conn.commit()
    conn.close()


def get_session(session_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_participant_by_token(token):
    conn = get_conn()
    row = conn.execute("SELECT * FROM participants WHERE token = ?", (token,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_participants_by_session(session_id):
    conn = get_conn()
    rows = conn.execute("SELECT * FROM participants WHERE session_id = ?", (session_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def submit_response(token, response_text):
    conn = get_conn()
    conn.execute(
        "UPDATE participants SET response_text = ?, submitted_at = ? WHERE token = ?",
        (response_text, datetime.utcnow().isoformat(), token)
    )
    conn.commit()
    conn.close()


def save_parsed_json(token, parsed_json):
    conn = get_conn()
    conn.execute(
        "UPDATE participants SET parsed_json = ? WHERE token = ?",
        (json.dumps(parsed_json), token)
    )
    conn.commit()
    conn.close()


def save_result(result_id, session_id, overlap_slots, near_miss_slots, summary, ical_content):
    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO results (id, session_id, overlap_slots, near_miss_slots, summary, ical_content, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (result_id, session_id, json.dumps(overlap_slots), json.dumps(near_miss_slots),
         summary, ical_content, datetime.utcnow().isoformat())
    )
    conn.execute("UPDATE sessions SET status = 'consolidated' WHERE id = ?", (session_id,))
    conn.commit()
    conn.close()


def get_result(session_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM results WHERE session_id = ?", (session_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_response_stats(session_id):
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) FROM participants WHERE session_id = ?", (session_id,)).fetchone()[0]
    responded = conn.execute(
        "SELECT COUNT(*) FROM participants WHERE session_id = ? AND response_text IS NOT NULL",
        (session_id,)
    ).fetchone()[0]
    conn.close()
    return {"total": total, "responded": responded}
