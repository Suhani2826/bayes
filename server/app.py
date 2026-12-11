"""Local web server the desktop app talks to.

Run:  .venv/bin/python -m server.app
"""
import importlib.util
import shutil
import uuid

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import config, llm, pipeline, speech, tutor

app = FastAPI(title="Explainer Buddy")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/media", StaticFiles(directory=config.JOBS_DIR), name="media")


@app.get("/health")
def health():
    config.refresh()
    key = {"gemini": config.GEMINI_API_KEY, "groq": config.GROQ_API_KEY,
           "openrouter": config.OPENROUTER_API_KEY, "ollama": "local"}.get(config.LLM_PROVIDER, "")
    voice = (config.PIPER_DIR / f"{config.PIPER_VOICE}.onnx").exists()
    manim = importlib.util.find_spec("manim") is not None
    problems = []
    if not key:
        problems.append(f"No API key for {config.LLM_PROVIDER}: add it to .env")
    if not manim:
        problems.append("Manim is not installed")
    if not voice:
        problems.append("Narration voice not downloaded")
    if not shutil.which("ffmpeg"):
        problems.append("ffmpeg not found")
    return {"ok": not problems, "provider": config.LLM_PROVIDER, "problems": problems}


@app.post("/ask")
async def ask(audio: UploadFile | None = File(None), text: str | None = Form(None),
              previous_job_id: str | None = Form(None)):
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


@app.post("/explain")
def explain(audio: UploadFile | None = File(None), text: str | None = Form(None),
            image: UploadFile | None = File(None)):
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
        return tutor.explain(question, shot, image.content_type if image else "image/jpeg")
    except llm.LLMError as e:
        return {"kind": "error", "question": question, "error": str(e), "steps": []}
    except ValueError:  # unparseable reply
        return {"kind": "error", "question": question, "error": "I got confused. Ask me again?", "steps": []}


@app.get("/speak")
def speak(text: str):
    """Voice for one sentence (cached)."""
    if not text.strip() or len(text) > 600:
        raise HTTPException(400, "Bad text")
    return FileResponse(tutor.speak_cached(text.strip()), media_type="audio/wav")


@app.get("/jobs")
def jobs():
    return pipeline.recent()


@app.get("/jobs/{job_id}")
def job(job_id: str):
    j = pipeline.get(job_id)
    if not j:
        raise HTTPException(404, "No such job")
    j.pop("history", None)
    return j


if __name__ == "__main__":
    uvicorn.run(app, host=config.HOST, port=config.PORT)
