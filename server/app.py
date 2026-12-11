"""Local web server the desktop app talks to.

Run:  .venv/bin/python -m server.app
"""
import importlib.util
import shutil
import subprocess
import threading
import uuid

import uvicorn
from dotenv import set_key
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, llm, pipeline, screen_video, speech, tutor

app = FastAPI(title="Explainer Buddy")
# Only the desktop app's own pages (loaded from files, so their origin is "null") may call this server.
app.add_middleware(CORSMiddleware, allow_origins=["null"], allow_methods=["*"], allow_headers=["*"])
app.mount("/media", StaticFiles(directory=config.JOBS_DIR), name="media")


def _http(fn, *args, **kw):
    """Run a pipeline call, turning its errors into friendly HTTP errors."""
    try:
        return fn(*args, **kw)
    except KeyError:
        raise HTTPException(404, "Not found")
    except (RuntimeError, ValueError) as e:
        raise HTTPException(409, str(e))


@app.get("/health")
def health():
    config.refresh()
    key = {"gemini": config.GEMINI_API_KEY, "groq": config.GROQ_API_KEY,
           "openrouter": config.OPENROUTER_API_KEY, "ollama": "local"}.get(config.LLM_PROVIDER, "")
    voice = (config.PIPER_DIR / f"{config.PIPER_VOICE}.onnx").exists()
    manim = importlib.util.find_spec("manim") is not None
    problems = []
    if not key:
        problems.append(f"No API key for {config.LLM_PROVIDER}: add it in Settings")
    if not manim:
        problems.append("Manim is not installed")
    if not voice:
        problems.append("Narration voice not downloaded")
    if not shutil.which("ffmpeg"):
        problems.append("ffmpeg not found")
    return {"ok": not problems, "provider": config.LLM_PROVIDER, "problems": problems, "api": 2}


# ---------------------------------------------------------------- quick questions (bubble)

@app.post("/ask")
async def ask(audio: UploadFile | None = File(None), text: str | None = Form(None),
              previous_job_id: str | None = Form(None)):
    """Quick path: question -> finished video, no editing step."""
    if not audio and not (text and text.strip()):
        raise HTTPException(400, "Send either audio or text.")
    job_id = uuid.uuid4().hex[:10]
    audio_path = None
    if audio:
        d = config.JOBS_DIR / job_id
        d.mkdir(parents=True, exist_ok=True)
        audio_path = d / "question.webm"
        audio_path.write_bytes(await audio.read())
    return pipeline.start(text=text.strip() if text else None, audio_path=audio_path,
                          previous_job_id=previous_job_id, job_id=job_id)


@app.post("/transcribe")
def transcribe(audio: UploadFile = File(...)):
    """Voice -> text only (the Studio puts it in the prompt box so it can be edited)."""
    tmp = config.JOBS_DIR / "live" / f"dictation_{uuid.uuid4().hex[:6]}.webm"
    tmp.parent.mkdir(exist_ok=True)
    tmp.write_bytes(audio.file.read())
    try:
        return {"text": speech.transcribe(tmp)}
    finally:
        tmp.unlink(missing_ok=True)


@app.post("/explain")
def explain(audio: UploadFile | None = File(None), text: str | None = Form(None),
            image: UploadFile | None = File(None), voice: str = Form("")):
    """Live tutor: the student's question (voice or text) + a screenshot -> steps that point at the screen."""
    question = (text or "").strip()
    if audio:
        tmp = tutor.LIVE_DIR / "question.webm"
        tmp.write_bytes(audio.file.read())
        question = speech.transcribe(tmp)
    if not question:
        return {"kind": "error", "error": "I couldn't hear that. Try again a little closer to the mic?", "steps": []}
    shot = image.file.read() if image else None
    try:
        return tutor.explain(question, shot, image.content_type if image else "image/jpeg", voice=voice)
    except llm.LLMError as e:
        return {"kind": "error", "question": question, "error": str(e), "steps": []}
    except ValueError:  # unparseable reply
        return {"kind": "error", "question": question, "error": "I got confused. Ask me again?", "steps": []}


@app.get("/speak")
def speak(text: str, voice: str = ""):
    """Voice for one sentence (cached)."""
    if not text.strip() or len(text) > 600:
        raise HTTPException(400, "Bad text")
    return FileResponse(tutor.speak_cached(text.strip(), voice), media_type="audio/wav")


# ---------------------------------------------------------------- Video Studio

@app.post("/plan")
def plan(body: dict = Body(...)):
    """Studio: question -> editable lesson plan (nothing is rendered until /render)."""
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Type or say what the video should explain.")
    return pipeline.start(text=text, audio_path=None, previous_job_id=body.get("previous_job_id"), auto=False,
                          level=body.get("level", ""), length=body.get("length", ""), voice=body.get("voice", ""))


def _editable(job_id: str):
    j = pipeline.get(job_id)
    if not j:
        raise HTTPException(404, "Not found")
    if j.get("kind") == "screen":
        raise HTTPException(409, "Screen videos can't be edited scene by scene. Make a new one from the explanation.")
    return j


@app.put("/jobs/{job_id}/plan")
def put_plan(job_id: str, body: dict = Body(...)):
    _editable(job_id)
    return _http(pipeline.set_plan, job_id, body.get("title"), body.get("scenes") or [])


@app.post("/jobs/{job_id}/render")
def render_all(job_id: str):
    _editable(job_id)
    return _http(pipeline.render_job, job_id)


@app.post("/jobs/{job_id}/scenes/{sid}/redo")
def redo(job_id: str, sid: int, body: dict = Body(default={})):
    j = _editable(job_id)
    if not any(s["sid"] == sid for s in j["scenes"]):
        raise HTTPException(404, "No such scene")
    return _http(pipeline.redo_scene, job_id, sid, (body or {}).get("instruction", ""))


@app.patch("/jobs/{job_id}")
def rename(job_id: str, body: dict = Body(...)):
    return _http(pipeline.rename, job_id, (body.get("title") or "")[:120])


@app.delete("/jobs/{job_id}")
def delete_job(job_id: str):
    _http(pipeline.delete, job_id)
    return {"ok": True}


@app.get("/jobs")
def jobs():
    return pipeline.recent()


@app.get("/library")
def library():
    return pipeline.library()


@app.get("/jobs/{job_id}")
def job(job_id: str):
    j = pipeline.get(job_id)
    if not j:
        raise HTTPException(404, "No such job")
    j.pop("history", None)
    return j


# ---------------------------------------------------------------- saved screen explanations

@app.get("/live")
def live_list():
    return tutor.recent()


@app.get("/live/{eid}")
def live_get(eid: str):
    r = tutor.get(eid)
    if not r:
        raise HTTPException(404, "Not found")
    return r


@app.delete("/live/{eid}")
def live_delete(eid: str):
    _http(tutor.delete, eid)
    return {"ok": True}


@app.post("/live/{eid}/video")
def live_video(eid: str, body: dict = Body(default={})):
    """Turn a saved screen explanation into a video (cursor, marks, notes and voice over the screenshot)."""
    return _http(screen_video.start_job, eid, (body or {}).get("voice", ""))


# ---------------------------------------------------------------- settings

SETTINGS = {  # .env key -> allowed values (None = free text)
    "LLM_PROVIDER": ["gemini", "groq", "openrouter", "ollama"],
    "GEMINI_API_KEY": None, "GROQ_API_KEY": None, "OPENROUTER_API_KEY": None,
    "STUDENT_LEVEL": None,  # "auto" or free text like "age 10", "university"
    "LESSON_LENGTH": ["auto", "short", "full"],
    "PIPER_VOICE": None,
    "MANIM_QUALITY": ["l", "m", "h"],
    "WHISPER_MODEL": ["tiny.en", "base.en", "small.en"],
}
SECRETS = {"GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"}


@app.get("/settings")
def get_settings():
    config.refresh()
    out = {}
    for k in SETTINGS:
        v = getattr(config, k, "")
        out[k] = ("•" * 8 + v[-4:]) if (k in SECRETS and v) else v
    return {"values": out, "choices": {k: v for k, v in SETTINGS.items() if v}}


@app.put("/settings")
def put_settings(body: dict = Body(...)):
    env = config.ROOT / ".env"
    env.touch(mode=0o600, exist_ok=True)
    old_whisper = config.WHISPER_MODEL
    for k, v in body.items():
        if k not in SETTINGS or not isinstance(v, str):
            continue
        v = v.strip()
        if k in SECRETS and (not v or "•" in v):
            continue  # unchanged (the app only ever sees the masked key)
        if SETTINGS[k] and v not in SETTINGS[k]:
            raise HTTPException(400, f"{k} must be one of {SETTINGS[k]}")
        if k == "PIPER_VOICE" and v not in speech.installed_voices():
            raise HTTPException(400, "Download that voice first.")
        if len(v) > 200 or any(c in v for c in "\n\r\"'#"):
            raise HTTPException(400, f"Bad value for {k}")
        set_key(str(env), k, v, quote_mode="never")
    config.refresh()
    if config.WHISPER_MODEL != old_whisper:
        speech.reset_whisper()
    return get_settings()


# ---------------------------------------------------------------- voices

VOICES = {  # name -> (description, path on the piper-voices repo)
    "en_US-lessac-medium": ("US English, clear (default)", "en/en_US/lessac/medium"),
    "en_US-amy-medium": ("US English, warm", "en/en_US/amy/medium"),
    "en_US-ryan-medium": ("US English, deeper", "en/en_US/ryan/medium"),
    "en_US-hfc_female-medium": ("US English, bright", "en/en_US/hfc_female/medium"),
    "en_GB-alan-medium": ("British English", "en/en_GB/alan/medium"),
    "en_GB-alba-medium": ("Scottish English", "en/en_GB/alba/medium"),
}
_downloading: dict[str, str] = {}  # name -> "downloading" | error text


@app.get("/voices")
def voices():
    have = set(speech.installed_voices())
    names = list(VOICES) + sorted(have - set(VOICES))
    return [{"name": n, "label": VOICES.get(n, (n, ""))[0], "installed": n in have,
             "state": _downloading.get(n, ""), "current": n == config.PIPER_VOICE} for n in names]


@app.post("/voices/{name}/download")
def download_voice(name: str):
    if name not in VOICES:
        raise HTTPException(404, "Unknown voice")
    if _downloading.get(name) == "downloading":
        return {"state": "downloading"}
    _downloading[name] = "downloading"

    def fetch():
        base = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/{VOICES[name][1]}/{name}"
        d = config.PIPER_DIR
        d.mkdir(parents=True, exist_ok=True)
        try:
            for ext in (".onnx", ".onnx.json"):  # model first: the .json marks the voice as installed
                part = d / f"{name}{ext}.part"
                subprocess.run(["curl", "-fsSL", "--retry", "5", "-C", "-", "-o", str(part), base + ext],
                               check=True, timeout=900)
                part.replace(d / f"{name}{ext}")
            _downloading.pop(name, None)
        except Exception as e:
            _downloading[name] = f"Download failed: {e}"

    threading.Thread(target=fetch, daemon=True).start()
    return {"state": "downloading"}


if __name__ == "__main__":
    uvicorn.run(app, host=config.HOST, port=config.PORT)
