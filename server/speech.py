"""Local, free speech: faster-whisper for voice -> text, Piper for text -> voice."""
import subprocess
import threading
import wave
from pathlib import Path

from . import config

_whisper = None
_lock = threading.Lock()


def transcribe(audio_path: Path) -> str:
    global _whisper
    with _lock:
        if _whisper is None:
            from faster_whisper import WhisperModel
            print(f"[stt] loading Whisper '{config.WHISPER_MODEL}' (first time downloads it)")
            _whisper = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
        segments, _ = _whisper.transcribe(_decode(audio_path), beam_size=1, vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip()


def _decode(audio_path: Path):
    """Decode any audio (webm from the mic, wav...) to 16 kHz mono float32 with ffmpeg.

    Avoids faster-whisper's PyAV decoder, whose version pinning breaks easily.
    """
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio_path), "-f", "f32le", "-ac", "1",
                          "-ar", "16000", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


_voices: dict = {}


def installed_voices() -> list[str]:
    return sorted(p.stem for p in config.PIPER_DIR.glob("*.onnx") if (p.parent / f"{p.name}.json").exists())


def speak(text: str, out_wav: Path, voice: str | None = None) -> float:
    """Write narration to out_wav and return its length in seconds."""
    name = voice or config.PIPER_VOICE
    if name not in installed_voices():
        name = config.PIPER_VOICE
    with _lock:
        if name not in _voices:
            from piper import PiperVoice
            model = config.PIPER_DIR / f"{name}.onnx"
            if not model.exists():
                raise FileNotFoundError(
                    f"Voice model missing: {model}. Run: .venv/bin/python -m piper.download_voices "
                    f"--download-dir models/piper {name}")
            _voices[name] = PiperVoice.load(str(model))
        with wave.open(str(out_wav), "wb") as wf:
            _voices[name].synthesize_wav(text, wf)
    with wave.open(str(out_wav), "rb") as wf:
        return wf.getnframes() / wf.getframerate()


def reset_whisper():
    """Forget the loaded speech-recognition model (after the model setting changes)."""
    global _whisper
    with _lock:
        _whisper = None
