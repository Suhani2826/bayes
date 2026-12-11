"""Live screen tutor: screenshot + question -> spoken steps that point at the screen."""
import hashlib
import json
import threading
import shutil
import time
import uuid
from collections import deque
from pathlib import Path

from . import config, llm, prompts, speech

LIVE_DIR = config.JOBS_DIR / "live"
LIVE_DIR.mkdir(parents=True, exist_ok=True)

_history: deque = deque(maxlen=10)  # last exchanges, so "wait, why?" works
_hist_lock = threading.Lock()

TUTOR_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "kind": {"type": "STRING", "enum": ["explain", "video", "chat"]},
        "title": {"type": "STRING"},
        "video_topic": {"type": "STRING"},
        "steps": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {
                "say": {"type": "STRING"},
                "box_2d": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                "mark": {"type": "STRING", "enum": ["circle", "underline", "box", "point"]},
                "note": {"type": "STRING"},
            },
            "required": ["say", "box_2d", "mark"],
        }},
    },
    "required": ["kind", "steps"],
    "propertyOrdering": ["kind", "title", "video_topic", "steps"],
}


def explain(question: str, image: bytes | None, mime: str = "image/jpeg", voice: str = "") -> dict:
    config.refresh()
    with _hist_lock:
        history = list(_history)
    t = time.time()
    raw = llm.complete(prompts.tutor_system(config.STUDENT_LEVEL),
                       prompts.tutor_user(question, history, image is not None),
                       json_mode=TUTOR_SCHEMA if config.LLM_PROVIDER == "gemini" else True,
                       temperature=0.4, code=True, images=[(mime, image)] if image else None)
    result = _parse(raw)
    result["question"] = question
    result["seconds"] = round(time.time() - t, 1)
    result["id"] = uuid.uuid4().hex[:10]
    result["created"] = time.time()
    result["voice"] = voice or config.PIPER_VOICE
    with _hist_lock:
        _history.append({"question": question, "answer": " ".join(s["say"] for s in result["steps"])})
    # Make the first step's voice right away so playback can start the moment the reply arrives.
    if result["steps"]:
        speak_cached(result["steps"][0]["say"], result["voice"])
    _save(result, image)
    return result


def _parse(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0]
    data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    steps = []
    for s in data.get("steps", [])[:8]:
        say = (s.get("say") or "").strip()
        if not say:
            continue
        box = s.get("box_2d") or []
        if len(box) == 4:
            ymin, xmin, ymax, xmax = (max(0, min(1000, int(v))) for v in box)
            box = [min(ymin, ymax), min(xmin, xmax), max(ymin, ymax), max(xmin, xmax)]
            if box[2] - box[0] < 2 or box[3] - box[1] < 2:  # degenerate: treat as a point
                box = [max(0, box[0] - 8), max(0, box[1] - 8), min(1000, box[2] + 8), min(1000, box[3] + 8)]
        else:
            box = []
        steps.append({"say": say, "box_2d": box, "mark": s.get("mark") or "point",
                      "note": (s.get("note") or "").strip()[:80]})
    if not steps:
        raise llm.LLMError("The AI didn't say anything. Try asking again.")
    return {"kind": data.get("kind") or "explain", "title": data.get("title") or "",
            "video_topic": (data.get("video_topic") or "").strip(), "steps": steps}


def speak_cached(text: str, voice: str = "") -> Path:
    """Narration for one step, cached by voice + text, so the app can fetch upcoming steps early."""
    voice = voice or config.PIPER_VOICE
    key = hashlib.sha1(f"{voice}|{text}".encode()).hexdigest()[:16]
    wav = LIVE_DIR / f"say_{key}.wav"
    if not wav.exists():
        tmp = wav.with_suffix(".tmp.wav")
        speech.speak(text, tmp, voice)
        tmp.replace(wav)
    return wav


def _save(result: dict, image: bytes | None):
    """Keep every explanation (screenshot + answer) so it can be revisited or turned into a video."""
    if result.get("kind") not in ("explain", "video"):
        return
    d = LIVE_DIR / result["id"]
    d.mkdir(parents=True, exist_ok=True)
    if image:
        (d / "screen.jpg").write_bytes(image)
    (d / "answer.json").write_text(json.dumps(result, indent=2))


def get(eid: str) -> dict | None:
    f = LIVE_DIR / eid / "answer.json"
    if not (eid.isalnum() and f.exists()):
        return None
    r = json.loads(f.read_text())
    r["screen_url"] = f"/media/live/{eid}/screen.jpg" if (LIVE_DIR / eid / "screen.jpg").exists() else None
    return r


def recent(limit: int = 60) -> list[dict]:
    out = []
    for f in sorted(LIVE_DIR.glob("*/answer.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]:
        r = get(f.parent.name)
        if r:
            out.append({k: r.get(k) for k in ("id", "title", "question", "created", "screen_url", "kind")}
                       | {"steps": len(r.get("steps", [])), "transcript": " ".join(s["say"] for s in r.get("steps", []))})
    return out


def delete(eid: str):
    d = LIVE_DIR / eid
    if not (eid.isalnum() and d.is_dir()):
        raise KeyError(eid)
    shutil.rmtree(d)
