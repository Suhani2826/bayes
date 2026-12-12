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
            print(f"[stt] loading Whisper '{whisper_model()}' (first time downloads it)")
            _whisper = WhisperModel(whisper_model(), device="cpu", compute_type="int8")
        segments, _ = _whisper.transcribe(_decode(audio_path), beam_size=1, vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip()


def whisper_model() -> str:
    """The ".en" models only understand English; other languages need the multilingual one."""
    m = config.WHISPER_MODEL
    return m[:-3] if not config.english() and m.endswith(".en") else m


def _decode(audio_path: Path):
    """Decode any audio (webm from the mic, wav...) to 16 kHz mono float32 with ffmpeg.

    Avoids faster-whisper's PyAV decoder, whose version pinning breaks easily.
    """
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(audio_path), "-f", "f32le", "-ac", "1",
                          "-ar", "16000", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


_voices: dict = {}
_kokoro = None
KOKORO_DIR = config.ROOT / "models" / "kokoro"
KOKORO_FILES = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")
# Kokoro voice name prefix -> language code for its pronunciation rules.
KOKORO_LANG = {"a": "en-us", "b": "en-gb", "e": "es", "f": "fr-fr", "h": "hi", "i": "it", "p": "pt-br",
               "j": "ja", "z": "cmn"}


def kokoro_installed() -> bool:
    return all((KOKORO_DIR / f).exists() for f in KOKORO_FILES)


def installed_voices() -> list[str]:
    piper = sorted(p.stem for p in config.PIPER_DIR.glob("*.onnx") if (p.parent / f"{p.name}.json").exists())
    return piper + (["kokoro:" + v for v in KOKORO_VOICES] if kokoro_installed() else [])


KOKORO_VOICES = ["af_heart", "af_bella", "am_michael", "am_fenrir", "bf_emma", "bm_george",
                 "ef_dora", "ff_siwis", "hf_alpha", "hm_omega", "if_sara", "pf_dora"]


def _speak_kokoro(text: str, out_wav: Path, name: str):
    global _kokoro
    import numpy as np
    if _kokoro is None:
        from kokoro_onnx import Kokoro
        _kokoro = Kokoro(str(KOKORO_DIR / KOKORO_FILES[0]), str(KOKORO_DIR / KOKORO_FILES[1]))
    samples, rate = _kokoro.create(text, voice=name, speed=1.0, lang=KOKORO_LANG.get(name[0], "en-us"))
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(rate)
        wf.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())


def speak(text: str, out_wav: Path, voice: str | None = None) -> float:
    """Write narration to out_wav and return its length in seconds."""
    name = voice or config.PIPER_VOICE
    if name not in installed_voices():
        name = config.PIPER_VOICE if config.PIPER_VOICE in installed_voices() else "en_US-lessac-medium"
    if name.startswith("kokoro:"):
        with _lock:
            _speak_kokoro(text, out_wav, name.split(":", 1)[1])
        with wave.open(str(out_wav), "rb") as wf:
            return wf.getnframes() / wf.getframerate()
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
