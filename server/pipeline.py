"""A job = one question -> one video. Scenes render in parallel and stream to the app as they finish."""
import json
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, llm, prompts, render, speech

_jobs: dict[str, dict] = {}
_lock = threading.Lock()


def get(job_id: str) -> dict | None:
    """A job from memory, or from disk if the server restarted since it was made."""
    with _lock:
        job = _jobs.get(job_id)
        if job:
            return json.loads(json.dumps(job))
    f = config.JOBS_DIR / job_id / "job.json"
    if job_id.isalnum() and f.exists():
        job = json.loads(f.read_text())
        if job.get("status") not in ("done", "error"):  # server stopped mid-way
            job["status"], job["error"] = "error", "This video was interrupted. Ask the question again."
        return job
    return None


def recent(limit: int = 50) -> list[dict]:
    """Finished videos, newest first, for the "My videos" list."""
    out = []
    for f in sorted(config.JOBS_DIR.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            j = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if j.get("status") == "done" and j.get("video_url"):
            out.append({k: j.get(k) for k in ("id", "title", "question", "created", "video_url")})
            if len(out) >= limit:
                break
    return out


def _update(job: dict, **fields):
    with _lock:
        job.update(fields)
        job["updated"] = time.time()
        (config.JOBS_DIR / job["id"] / "job.json").write_text(json.dumps(job, indent=2))


def _log(job: dict, msg: str):
    print(f"[{job['id']}] {msg}")
    with _lock:
        job["log"].append(msg)


def start(*, text: str | None, audio_path: Path | None, previous_job_id: str | None, job_id: str | None = None) -> dict:
    job_id = job_id or uuid.uuid4().hex[:10]
    (config.JOBS_DIR / job_id).mkdir(parents=True, exist_ok=True)
    history = []
    if previous_job_id and (prev := get(previous_job_id)):
        history = prev.get("history", []) + [{"question": prev["question"], "title": prev.get("title"),
                                              "scenes": prev.get("scenes", [])}]
    job = {"id": job_id, "status": "listening" if audio_path else "planning", "question": text or "",
           "title": "", "scenes": [], "video_url": None, "error": None, "log": [],
           "history": history, "created": time.time(), "updated": time.time()}
    with _lock:
        _jobs[job_id] = job
    threading.Thread(target=_run, args=(job, audio_path), daemon=True).start()
    return get(job_id)


def _run(job: dict, audio_path: Path | None):
    work = config.JOBS_DIR / job["id"]
    config.refresh()
    try:
        if audio_path:
            question = speech.transcribe(audio_path)
            if not question:
                _update(job, status="error", error="I couldn't hear anything. Try again a bit closer to the mic?")
                return
            _update(job, question=question, status="planning")
        _log(job, f"question: {job['question']}")

        board = _make_storyboard(job)
        if board["kind"] == "chat":
            # Not a lesson ("hi", "where are my videos?"): just answer out loud, no video.
            wav = work / "reply.wav"
            speech.speak(board["reply"], wav)
            _update(job, status="reply", title="", reply=board["reply"], reply_url=f"/media/{job['id']}/reply.wav")
            _log(job, f"chat reply: {board['reply']}")
            return
        scenes = [{"index": i, "narration": s["narration"], "visual": s["visual"], "status": "waiting",
                   "url": None, "duration": None} for i, s in enumerate(board["scenes"])]
        _update(job, title=board["title"], scenes=scenes, status="drawing")
        (work / "storyboard.json").write_text(json.dumps(board, indent=2))

        def do_scene(i: int) -> Path:
            sc = job["scenes"][i]
            _set_scene(job, i, status="drawing")
            wav = work / f"scene{i + 1}.wav"
            dur = speech.speak(sc["narration"], wav)
            mp4 = render.render_scene(board, i, dur, work, lambda m: _log(job, m))
            final = render.mux(mp4, wav, work / f"scene{i + 1}_final.mp4")
            _set_scene(job, i, status="ready", url=f"/media/{job['id']}/{final.name}",
                       duration=render.media_duration(final))
            return final

        with ThreadPoolExecutor(max_workers=config.PARALLEL_SCENES) as pool:
            futures = [pool.submit(do_scene, i) for i in range(len(scenes))]
            parts = []
            for i, f in enumerate(futures):
                try:
                    parts.append(f.result())
                except Exception as e:  # one broken scene shouldn't sink the whole video
                    _log(job, f"scene {i + 1} failed completely: {e}")
                    _set_scene(job, i, status="failed")
        if not parts:
            raise RuntimeError("No scenes could be rendered.")
        full = render.concat(parts, work / "video.mp4")
        _update(job, status="done", video_url=f"/media/{job['id']}/{full.name}")
        _log(job, "done")
    except llm.LLMError as e:
        _update(job, status="error", error=str(e))
    except Exception as e:
        traceback.print_exc()
        _update(job, status="error", error=f"{type(e).__name__}: {e}")


def _set_scene(job: dict, i: int, **fields):
    with _lock:
        job["scenes"][i].update(fields)
    _update(job)


STORYBOARD_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "kind": {"type": "STRING", "enum": ["lesson", "chat"]},
        "reply": {"type": "STRING"},
        "level": {"type": "STRING"},
        "title": {"type": "STRING"},
        "outline": {"type": "ARRAY", "items": {"type": "STRING"}},
        "key_ideas": {"type": "ARRAY", "items": {"type": "STRING"}},
        "worked_example": {"type": "STRING"},
        "misconception": {"type": "STRING"},
        "scenes": {"type": "ARRAY", "items": {
            "type": "OBJECT",
            "properties": {"narration": {"type": "STRING"}, "visual": {"type": "STRING"}},
            "required": ["narration", "visual"]}},
    },
    "required": ["kind", "title", "scenes"],
    # Plan first, then write scenes: the order makes the model think before narrating.
    "propertyOrdering": ["kind", "reply", "level", "title", "outline", "key_ideas", "worked_example", "misconception", "scenes"],
}


def _make_storyboard(job: dict, tries: int = 3) -> dict:
    """Plan the lesson. Asks again if the AI's reply isn't usable."""
    user = prompts.storyboard_user(job["question"], job["history"])
    for attempt in range(1, tries + 1):
        raw = llm.complete(prompts.storyboard_system(config.STUDENT_LEVEL), user, temperature=0.6, code=True,
                           json_mode=STORYBOARD_SCHEMA if config.LLM_PROVIDER == "gemini" else True)
        try:
            return _parse_storyboard(raw)
        except (ValueError, llm.LLMError) as e:  # JSONDecodeError is a ValueError
            _log(job, f"storyboard attempt {attempt} unusable: {e}")
            if attempt == tries:
                raise llm.LLMError("The AI couldn't plan this lesson. Try asking again, maybe in simpler words.")


def _parse_storyboard(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0]
    start, end = raw.find("{"), raw.rfind("}")
    board = json.loads(raw[start:end + 1])
    if board.get("kind") == "chat":
        reply = (board.get("reply") or "").strip()
        if not reply:
            raise llm.LLMError("The AI chose to chat but wrote no reply.")
        return {"kind": "chat", "reply": reply}
    scenes = [s for s in board.get("scenes", []) if s.get("narration") and s.get("visual")]
    if not scenes:
        raise llm.LLMError(f"The AI returned a storyboard with no scenes: {raw[:300]}")
    return {"kind": "lesson", "title": board.get("title") or "Explainer", "level": board.get("level", ""),
            "outline": board.get("outline", []), "key_ideas": board.get("key_ideas", []), "worked_example": board.get("worked_example", ""),
            "misconception": board.get("misconception", ""), "scenes": scenes[:12]}
