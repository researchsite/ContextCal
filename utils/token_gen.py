import uuid
import hashlib


def generate_session_id():
    return str(uuid.uuid4())


def generate_participant_token(session_id: str, participant_name: str) -> str:
    raw = f"{session_id}:{participant_name}:{uuid.uuid4()}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def generate_result_id():
    return str(uuid.uuid4())
