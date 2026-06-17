import os
import tempfile
import numpy as np

try:
    from faster_whisper import WhisperModel
    _MODEL = None

    def _get_model():
        global _MODEL
        if _MODEL is None:
            _MODEL = WhisperModel("base", device="cpu", compute_type="int8")
        return _MODEL

    def transcribe_audio(audio_bytes: bytes, sample_rate: int = 16000) -> str:
        model = _get_model()
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            import wave
            with wave.open(f.name, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sample_rate)
                wf.writeframes(audio_bytes)
            tmp_path = f.name

        segments, _ = model.transcribe(tmp_path, beam_size=5)
        os.unlink(tmp_path)
        return " ".join(seg.text for seg in segments).strip()

    WHISPER_AVAILABLE = True

except ImportError:
    WHISPER_AVAILABLE = False

    def transcribe_audio(audio_bytes: bytes, sample_rate: int = 16000) -> str:
        raise RuntimeError("faster-whisper not installed. Run: pip install faster-whisper")
