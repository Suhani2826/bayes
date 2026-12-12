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

from . import config, llm, pipeline, prompts, screen_video, speech, tutor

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
    "LANGUAGE_NAME": None,  # e.g. English, Hindi, Spanish
    "FACT_CHECK": ["on", "off"],
    "SANDBOX": ["on", "off"],
}
SECRETS = {"GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY"}


@app.get("/settings")
def get_settings():
    config.refresh()
    out = {}
    for k in SETTINGS:
        v = getattr(config, "LANGUAGE" if k == "LANGUAGE_NAME" else k, "")
        out[k] = ("•" * 8 + v[-4:]) if (k in SECRETS and v) else v
    return {"values": out, "choices": {k: v for k, v in SETTINGS.items() if v}}


@app.put("/settings")
def put_settings(body: dict = Body(...)):
    env = config.ROOT / ".env"
    env.touch(mode=0o600, exist_ok=True)
    old_whisper = speech.whisper_model()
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
    if speech.whisper_model() != old_whisper:
        speech.reset_whisper()
    return get_settings()


# ---------------------------------------------------------------- voices

VOICES = {  # name -> (description, language, path on the piper-voices repo)
    "en_US-lessac-medium": ("US English, clear (default)", "English", "en/en_US/lessac/medium"),
    "en_US-amy-medium": ("US English, warm", "English", "en/en_US/amy/medium"),
    "en_US-ryan-medium": ("US English, deeper", "English", "en/en_US/ryan/medium"),
    "en_US-hfc_female-medium": ("US English, bright", "English", "en/en_US/hfc_female/medium"),
    "en_GB-alan-medium": ("British English", "English", "en/en_GB/alan/medium"),
    "en_GB-alba-medium": ("Scottish English", "English", "en/en_GB/alba/medium"),
    "hi_IN-pratham-medium": ("Hindi", "Hindi", "hi/hi_IN/pratham/medium"),
    "hi_IN-priyamvada-medium": ("Hindi, female", "Hindi", "hi/hi_IN/priyamvada/medium"),
    "es_ES-davefx-medium": ("Spanish", "Spanish", "es/es_ES/davefx/medium"),
    "fr_FR-siwis-medium": ("French", "French", "fr/fr_FR/siwis/medium"),
    "de_DE-thorsten-medium": ("German", "German", "de/de_DE/thorsten/medium"),
}
KOKORO = {  # natural voices: one download (about 120 MB) gives all of them
    "af_heart": ("Natural US English, warm", "English"), "af_bella": ("Natural US English, bright", "English"),
    "am_michael": ("Natural US English, calm male", "English"), "am_fenrir": ("Natural US English, deep male", "English"),
    "bf_emma": ("Natural British English", "English"), "bm_george": ("Natural British English, male", "English"),
    "ef_dora": ("Natural Spanish", "Spanish"), "ff_siwis": ("Natural French", "French"),
    "hf_alpha": ("Natural Hindi", "Hindi"), "hm_omega": ("Natural Hindi, male", "Hindi"),
    "if_sara": ("Natural Italian", "Italian"), "pf_dora": ("Natural Portuguese", "Portuguese"),
}
KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
_downloading: dict[str, str] = {}  # name -> "downloading" | error text


@app.get("/voices")
def voices():
    have = set(speech.installed_voices())
    kok = speech.kokoro_installed()
    out = [{"name": "kokoro:" + n, "label": lab, "language": lang, "engine": "kokoro", "installed": kok,
            "state": _downloading.get("kokoro", ""), "current": "kokoro:" + n == config.PIPER_VOICE}
           for n, (lab, lang) in KOKORO.items()]
    out += [{"name": n, "label": lab, "language": lang, "engine": "piper", "installed": n in have,
             "state": _downloading.get(n, ""), "current": n == config.PIPER_VOICE}
            for n, (lab, lang, _) in VOICES.items()]
    return out


def _fetch(key: str, files: list[tuple[str, Path]]):
    try:
        for url, dest in files:  # the last file marks the voice as installed, so it goes last
            dest.parent.mkdir(parents=True, exist_ok=True)
            part = dest.with_name(dest.name + ".part")
            subprocess.run(["curl", "-fsSL", "--retry", "5", "-C", "-", "-o", str(part), url], check=True, timeout=1800)
            part.replace(dest)
        _downloading.pop(key, None)
    except Exception as e:
        _downloading[key] = f"Download failed: {e}"


@app.post("/voices/{name}/download")
def download_voice(name: str):
    if name.startswith("kokoro:"):
        key = "kokoro"
        files = [(KOKORO_URL + f, speech.KOKORO_DIR / f) for f in speech.KOKORO_FILES]
    elif name in VOICES:
        key = name
        base = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/{VOICES[name][2]}/{name}"
        files = [(base + ext, config.PIPER_DIR / f"{name}{ext}") for ext in (".onnx", ".onnx.json")]
    else:
        raise HTTPException(404, "Unknown voice")
    if _downloading.get(key) != "downloading":
        _downloading[key] = "downloading"
        threading.Thread(target=_fetch, args=(key, files), daemon=True).start()
    return {"state": "downloading"}


# ---------------------------------------------------------------- learning: quizzes, practice, export

@app.post("/jobs/{job_id}/quiz")
def quiz_result(job_id: str, body: dict = Body(...)):
    return _http(pipeline.save_quiz_result, job_id, int(body.get("score", 0)), int(body.get("total", 0)))


PRACTICE_SCHEMA = {"type": "OBJECT", "properties": {
    "problem": {"type": "STRING"}, "hint": {"type": "STRING"},
    "steps": {"type": "ARRAY", "items": {"type": "STRING"}}, "answer": {"type": "STRING"}},
    "required": ["problem", "hint", "steps", "answer"], "propertyOrdering": ["problem", "hint", "steps", "answer"]}


@app.post("/live/{eid}/practice")
def practice(eid: str):
    """A new problem like the one just explained, with a hint and a worked solution."""
    import json as _json
    r = tutor.get(eid)
    if not r:
        raise HTTPException(404, "Not found")
    config.refresh()
    shot = tutor.LIVE_DIR / eid / "screen.jpg"
    try:
        raw = llm.complete(prompts.PRACTICE_SYSTEM + prompts.language_rule(),
                           prompts.practice_user(r.get("question", ""), " ".join(s["say"] for s in r["steps"])),
                           json_mode=PRACTICE_SCHEMA if config.LLM_PROVIDER == "gemini" else True,
                           temperature=0.7, code=True,
                           images=[("image/jpeg", shot.read_bytes())] if shot.exists() else None)
        raw = raw.strip()
        return _json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
    except llm.LLMError as e:
        raise HTTPException(503, str(e))
    except ValueError:
        raise HTTPException(503, "I couldn't think of a good practice problem. Try again?")


@app.post("/jobs/{job_id}/export")
def export(job_id: str, body: dict = Body(default={})):
    """Make the file to export: the plain video, or one with the captions burned into the picture."""
    j = pipeline.get(job_id)
    if not j or not j.get("video_url"):
        raise HTTPException(404, "The video isn't finished yet.")
    work = config.JOBS_DIR / job_id
    if not (body or {}).get("captions"):
        return {"file": "video.mp4"}
    out, srt = work / "video_captioned.mp4", work / "video.srt"
    if not out.exists() or out.stat().st_mtime < (work / "video.mp4").stat().st_mtime:
        style = "FontName=Sans,FontSize=20,PrimaryColour=&H00FFFFFF,BackColour=&H99000000,BorderStyle=4,Outline=0,MarginV=18"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(work / "video.mp4"),
                        "-vf", f"subtitles=video.srt:force_style='{style}'", "-c:v", "libx264", "-preset", "veryfast",
                        "-c:a", "copy", "-sn", "-movflags", "+faststart", str(out)],
                       cwd=work, check=True, timeout=900)
    return {"file": out.name}


if __name__ == "__main__":
    uvicorn.run(app, host=config.HOST, port=config.PORT)
