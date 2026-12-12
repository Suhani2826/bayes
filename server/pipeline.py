"""Videos as editable projects.

A job is one video. Its life: plan (the AI writes a lesson plan) -> optionally edit the plan ->
render (every scene that isn't ready yet, in parallel) -> done. Afterwards any single scene can be
redone (with an optional change request), scenes can be reordered or removed, and the video is
re-joined. Scenes have a permanent id (`sid`) that names their files, so reordering never
re-renders anything.

Statuses: listening -> planning -> planned -> drawing -> done (or error / reply).
"""
import json
import re
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config, llm, prompts, render, speech

_jobs: dict[str, dict] = {}
_lock = threading.Lock()
_busy: set[str] = set()  # jobs with a render in progress


# ---------------------------------------------------------------- loading / saving

def _load(job_id: str) -> dict | None:
    """The live job dict (memory first, then disk)."""
    with _lock:
        if job_id in _jobs:
            return _jobs[job_id]
    f = config.JOBS_DIR / job_id / "job.json"
    if not (job_id.isalnum() and f.exists()):
        return None
    job = json.loads(f.read_text())
    _upgrade(job)
    if job.get("status") in ("listening", "planning", "drawing") and job_id not in _busy:
        # The server stopped mid-way. Keep what's usable.
        ready = [s for s in job["scenes"] if s.get("status") == "ready"]
        job["status"] = "planned" if job["scenes"] else "error"
        if not job["scenes"]:
            job["error"] = "This video was interrupted. Ask the question again."
        for s in job["scenes"]:
            if s.get("status") != "ready":
                s["status"] = "draft"
        if ready and len(ready) == len(job["scenes"]):
            job["status"] = "done"
        elif job.get("kind") == "screen":
            job["status"], job["error"] = "error", "This video was interrupted. Make it again from the explanation."
    with _lock:
        _jobs[job_id] = job
    return job


def _upgrade(job: dict):
    """Older jobs (before scenes had ids) keep working."""
    job.setdefault("kind", "video")
    job.setdefault("log", [])
    job.setdefault("history", [])
    job.setdefault("plan", {})
    for i, s in enumerate(job.get("scenes", [])):
        s.setdefault("sid", s.get("index", i) + 1)
        s.setdefault("status", "ready" if s.get("url") else "draft")
    job.setdefault("next_sid", max([s["sid"] for s in job.get("scenes", [])] or [0]) + 1)


def get(job_id: str) -> dict | None:
    job = _load(job_id)
    if not job:
        return None
    with _lock:
        out = json.loads(json.dumps(job))
    out["busy"] = job_id in _busy
    for i, s in enumerate(out["scenes"]):
        s["index"] = i
    return out


def _save(job: dict):
    job["updated"] = time.time()
    (config.JOBS_DIR / job["id"] / "job.json").write_text(json.dumps(job, indent=2))


def _update(job: dict, **fields):
    with _lock:
        job.update(fields)
        _save(job)


def _set_scene(job: dict, sid: int, **fields):
    with _lock:
        for s in job["scenes"]:
            if s["sid"] == sid:
                s.update(fields)
        _save(job)


def _log(job: dict, msg: str):
    print(f"[{job['id']}] {msg}")
    with _lock:
        job["log"].append(msg)
        job["log"] = job["log"][-200:]


def library() -> list[dict]:
    """Every video project, newest first (for the Library)."""
    out = []
    for f in sorted(config.JOBS_DIR.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            j = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if j.get("status") in ("reply",) or not j.get("scenes"):
            continue
        if j.get("video_url") and not j.get("thumb_url") and (f.parent / "video.mp4").exists():
            try:  # videos made before thumbnails existed
                render.thumbnail(f.parent / "video.mp4", f.parent / "thumb.jpg")
                j["thumb_url"] = f"/media/{j['id']}/thumb.jpg"
                if j["id"] in _jobs:
                    _jobs[j["id"]]["thumb_url"] = j["thumb_url"]
                f.write_text(json.dumps(j, indent=2))
            except Exception:
                pass
        out.append({"id": j["id"], "kind": j.get("kind", "video"), "title": j.get("title") or "Untitled",
                    "question": j.get("question", ""), "status": j.get("status"), "created": j.get("created"),
                    "updated": j.get("updated"), "video_url": j.get("video_url"), "thumb_url": j.get("thumb_url"),
                    "srt_url": j.get("srt_url"), "duration": round(sum(s.get("duration") or 0 for s in j["scenes"]))})
    return out


def recent(limit: int = 50) -> list[dict]:
    """Finished videos (used by the "My videos" list)."""
    return [j for j in library() if j["status"] == "done" and j["video_url"]][:limit]


# ---------------------------------------------------------------- creating

def start(*, text: str | None, audio_path: Path | None, previous_job_id: str | None, job_id: str | None = None,
          auto: bool = True, level: str = "", length: str = "", voice: str = "", minutes: int = 0) -> dict:
    """New video. auto=True plans and renders straight away; auto=False stops after planning (Studio)."""
    job_id = job_id or uuid.uuid4().hex[:10]
    (config.JOBS_DIR / job_id).mkdir(parents=True, exist_ok=True)
    history = []
    if previous_job_id and (prev := get(previous_job_id)):
        history = prev.get("history", []) + [{"question": prev["question"], "title": prev.get("title"),
                                              "scenes": prev.get("scenes", [])}]
    job = {"id": job_id, "kind": "video", "status": "listening" if audio_path else "planning",
           "question": text or "", "title": "", "scenes": [], "plan": {}, "next_sid": 1,
           "level": level, "length": length or "auto", "voice": voice, "minutes": int(minutes or 0),
           "video_url": None, "srt_url": None, "thumb_url": None, "error": None, "log": [],
           "history": history, "created": time.time(), "updated": time.time()}
    with _lock:
        _jobs[job_id] = job
        _busy.add(job_id)
    threading.Thread(target=_plan_then_maybe_render, args=(job, audio_path, auto), daemon=True).start()
    return get(job_id)


def _plan_then_maybe_render(job: dict, audio_path: Path | None, auto: bool):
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
        length = job.get("length") or config.LESSON_LENGTH
        if length in ("", "auto") and re.search(r"\blectures?\b", job["question"], re.I):
            length = "lecture"   # "give me a lecture on ..." from the bubble
            _update(job, length=length)
        if length == "lecture":
            board = _make_lecture(job)
        else:
            board = _make_storyboard(job)
        if board["kind"] == "lesson" and length != "lecture" and config.FACT_CHECK.lower() not in ("off", "0", "no"):
            _update(job, stage="checking")
            board = _check_storyboard(job, board)
        if board["kind"] == "chat":
            wav = work / "reply.wav"
            speech.speak(board["reply"], wav, job.get("voice"))
            _update(job, status="reply", reply=board["reply"], reply_url=f"/media/{job['id']}/reply.wav")
            return
        scenes = []
        for s in board["scenes"]:
            scenes.append({"sid": job["next_sid"], "narration": s["narration"], "visual": s["visual"],
                           "chapter": s.get("chapter"), "status": "draft", "url": None, "duration": None})
            job["next_sid"] += 1
        plan = {k: board.get(k) for k in ("level", "outline", "key_ideas", "worked_example", "misconception",
                                          "corrections", "chapters")}
        _update(job, title=board["title"], scenes=scenes, plan=plan, status="planned", stage="")
        (work / "storyboard.json").write_text(json.dumps(board, indent=2))
    except llm.LLMError as e:
        _update(job, status="error", error=str(e))
        return
    except Exception as e:
        traceback.print_exc()
        _update(job, status="error", error=f"{type(e).__name__}: {e}")
        return
    finally:
        with _lock:
            _busy.discard(job["id"])
    if auto:
        render_job(job["id"])


# ---------------------------------------------------------------- editing

def set_plan(job_id: str, title: str | None, scenes: list[dict]) -> dict:
    """Save an edited plan. Scenes keep their sid; changed text marks a scene for re-rendering."""
    job = _load(job_id)
    if not job:
        raise KeyError(job_id)
    if job_id in _busy:
        raise RuntimeError("This video is still being made. Wait for it to finish, then edit.")
    old = {s["sid"]: s for s in job["scenes"]}
    new = []
    for s in scenes:
        narration, visual = (s.get("narration") or "").strip(), (s.get("visual") or "").strip()
        if not narration:
            continue
        sid = s.get("sid")
        if sid in old:
            o = dict(old[sid])
            if o["narration"] != narration or o["visual"] != visual:
                o.update(narration=narration, visual=visual, status="draft", url=None, duration=None)
            if "chapter" in s:
                o["chapter"] = s["chapter"]
            new.append(o)
        else:
            new.append({"sid": job["next_sid"], "narration": narration, "visual": visual or narration,
                        "chapter": s.get("chapter"), "status": "draft", "url": None, "duration": None})
            job["next_sid"] += 1
    if not new:
        raise ValueError("A video needs at least one scene.")
    changed = [s["sid"] for s in new] != [s["sid"] for s in job["scenes"]] or any(s["status"] != "ready" for s in new)
    with _lock:
        job["scenes"] = new
        if title is not None and title.strip():
            job["title"] = title.strip()
        if changed and job["status"] == "done":
            job["status"] = "planned"  # needs joining again
        _save(job)
    if changed and all(s["status"] == "ready" for s in new):
        # Only reordered or removed scenes: just re-join, no AI needed.
        _finish(job)
    return get(job_id)


def rename(job_id: str, title: str) -> dict:
    job = _load(job_id)
    if not job:
        raise KeyError(job_id)
    _update(job, title=title.strip() or job["title"])
    return get(job_id)


def delete(job_id: str):
    if job_id in _busy:
        raise RuntimeError("This video is still being made.")
    d = config.JOBS_DIR / job_id
    if not (job_id.isalnum() and d.is_dir() and d.parent == config.JOBS_DIR):
        raise KeyError(job_id)
    shutil.rmtree(d)
    with _lock:
        _jobs.pop(job_id, None)


# ---------------------------------------------------------------- rendering

def render_job(job_id: str, only: dict[int, str] | None = None) -> dict:
    """Render every scene that isn't ready (or just `only` = {sid: change request}), then join them."""
    job = _load(job_id)
    if not job:
        raise KeyError(job_id)
    with _lock:
        if job_id in _busy:
            raise RuntimeError("Already working on this video.")
        _busy.add(job_id)
    if only:
        for sid in only:
            _set_scene(job, sid, status="draft")
    _update(job, status="drawing", error=None)
    threading.Thread(target=_render_worker, args=(job, only or {}), daemon=True).start()
    return get(job_id)


def redo_scene(job_id: str, sid: int, instruction: str = "") -> dict:
    return render_job(job_id, only={int(sid): instruction.strip()})


def _render_worker(job: dict, only: dict[int, str]):
    work = config.JOBS_DIR / job["id"]
    config.refresh()
    try:
        board = {"title": job["title"], **job.get("plan", {}),
                 "scenes": [{"narration": s["narration"], "visual": s["visual"]} for s in job["scenes"]]}
        chapters = job.get("plan", {}).get("chapters") or []

        def board_for(sid: int) -> tuple[dict, int]:
            """A long lecture is drawn chapter by chapter: each scene sees its own chapter's plan."""
            me = next(x for x in job["scenes"] if x["sid"] == sid)
            ch = me.get("chapter")
            if ch is None or not (0 <= ch < len(chapters)):
                return board, next(i for i, x in enumerate(job["scenes"]) if x["sid"] == sid)
            mine = [x for x in job["scenes"] if x.get("chapter") == ch]
            c = chapters[ch]
            return ({"title": f"{job['title']}: chapter {ch + 1}, {c['title']}", "level": job["plan"].get("level", ""),
                     "worked_example": c.get("worked_example", ""),
                     "scenes": [{"narration": x["narration"], "visual": x["visual"]} for x in mine]},
                    next(i for i, x in enumerate(mine) if x["sid"] == sid))
        todo = [s for s in job["scenes"] if (s["sid"] in only) or (not only and s["status"] != "ready")]

        def do_scene(s: dict) -> None:
            sid = s["sid"]
            sboard, index = board_for(sid)
            _set_scene(job, sid, status="drawing")
            wav = work / f"scene{sid}.wav"
            dur = speech.speak(s["narration"], wav, job.get("voice"))
            mp4 = render.render_scene(sboard, index, dur, work, lambda m: _log(job, m), sid=sid,
                                      instruction=only.get(sid, ""))
            final = render.mux(mp4, wav, work / f"scene{sid}_final.mp4")
            _set_scene(job, sid, status="ready", url=f"/media/{job['id']}/{final.name}?v={int(time.time())}",
                       duration=render.media_duration(final))

        with ThreadPoolExecutor(max_workers=config.PARALLEL_SCENES) as pool:
            for s, f in [(s, pool.submit(do_scene, s)) for s in todo]:
                try:
                    f.result()
                except Exception as e:  # one broken scene shouldn't sink the whole video
                    _log(job, f"scene {s['sid']} failed completely: {e}")
                    _set_scene(job, s["sid"], status="failed")
        _finish(job)
    except Exception as e:
        traceback.print_exc()
        _update(job, status="error", error=f"{type(e).__name__}: {e}")
    finally:
        with _lock:
            _busy.discard(job["id"])


def _finish(job: dict):
    """Join the ready scenes in plan order, write subtitles and a thumbnail."""
    work = config.JOBS_DIR / job["id"]
    ready = [s for s in job["scenes"] if s["status"] == "ready"]
    if not ready:
        _update(job, status="error", error="No scenes could be rendered.")
        return
    parts = [work / f"scene{s['sid']}_final.mp4" for s in ready]
    srt = work / "video.srt"
    srt.write_text(make_srt([(s["narration"], s["duration"] or render.media_duration(p)) for s, p in zip(ready, parts)]))
    marks, t = [], 0.0
    chapters = job.get("plan", {}).get("chapters") or []
    for s, p in zip(ready, parts):
        d = s["duration"] or render.media_duration(p)
        ch = s.get("chapter")
        if chapters and ch is not None and 0 <= ch < len(chapters):
            if not marks or marks[-1][0] != ch:
                marks.append([ch, t, t + d])
            else:
                marks[-1][2] = t + d
        t += d
    render.concat(parts, work / "video.mp4", subtitles=srt,
                  chapters=[(f"{c + 1}. {chapters[c]['title']}", a, b) for c, a, b in marks] or None)
    render.thumbnail(work / "video.mp4", work / "thumb.jpg")
    v = int(time.time())
    status = "done" if len(ready) == len(job["scenes"]) else "planned"
    _update(job, status=status, video_url=f"/media/{job['id']}/video.mp4?v={v}",
            srt_url=f"/media/{job['id']}/video.srt?v={v}", thumb_url=f"/media/{job['id']}/thumb.jpg?v={v}")
    _log(job, "joined video")


def make_srt(clips: list[tuple[str, float]]) -> str:
    """Subtitles: each clip's narration split into sentences, timed by word count."""
    import re
    out, t, n = [], 0.0, 1
    for text, dur in clips:
        sentences = [x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if x] or [text]
        words = sum(len(x.split()) for x in sentences) or 1
        speech_time = max(0.5, dur - 0.6)  # mux adds ~0.6 s of tail after the voice
        start = t
        for sent in sentences:
            end = start + speech_time * len(sent.split()) / words
            out.append(f"{n}\n{_ts(start)} --> {_ts(end)}\n{sent}\n")
            n, start = n + 1, end
        t += dur
    return "\n".join(out)


def _ts(sec: float) -> str:
    ms = int(round(sec * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


# ---------------------------------------------------------------- planning (AI)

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
    system = prompts.storyboard_system(job.get("level") or config.STUDENT_LEVEL,
                                       job.get("length") or config.LESSON_LENGTH)
    for attempt in range(1, tries + 1):
        raw = llm.complete(system, user, temperature=0.6, code=True,
                           json_mode=STORYBOARD_SCHEMA if config.LLM_PROVIDER == "gemini" else True)
        try:
            return _parse_storyboard(raw)
        except (ValueError, llm.LLMError) as e:  # JSONDecodeError is a ValueError
            _log(job, f"storyboard attempt {attempt} unusable: {e}")
            if attempt == tries:
                raise llm.LLMError("The AI couldn't plan this lesson. Try asking again, maybe in simpler words.")


CHECK_SCHEMA = {**STORYBOARD_SCHEMA, "properties": {
    **STORYBOARD_SCHEMA["properties"],
    "corrections": {"type": "ARRAY", "items": {"type": "STRING"}}},
    "required": ["title", "scenes", "corrections"],
    "propertyOrdering": ["title", "level", "outline", "key_ideas", "worked_example", "misconception", "scenes",
                         "corrections"]}


def _check_storyboard(job: dict, board: dict) -> dict:
    """Second pass: re-check every number and fact, and pin the visuals to the same numbers.

    If the check itself fails, the original plan is used (a slower start shouldn't become no video).
    """
    try:
        raw = llm.complete(prompts.CHECK_SYSTEM + prompts.language_rule(), prompts.check_user(board),
                           temperature=0.2, code=True,
                           json_mode=CHECK_SCHEMA if config.LLM_PROVIDER == "gemini" else True)
        raw = raw.strip()
        data = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
        scenes = [s for s in data.get("scenes", []) if s.get("narration") and s.get("visual")]
        if len(scenes) < max(1, len(board["scenes"]) - 1):
            raise ValueError("checker dropped scenes")
        fixed = {**board, "scenes": scenes[:12]}
        for k in ("title", "level", "outline", "key_ideas", "worked_example", "misconception"):
            if data.get(k):
                fixed[k] = data[k]
        fixed["corrections"] = [c for c in data.get("corrections", []) if c.strip()][:10]
        _log(job, f"fact check: {len(fixed['corrections'])} corrections")
        return fixed
    except (llm.LLMError, ValueError, TypeError, KeyError) as e:
        _log(job, f"fact check skipped: {e}")
        return board


LECTURE_SCHEMA = {"type": "OBJECT", "properties": {
    "level": {"type": "STRING"}, "title": {"type": "STRING"},
    "key_ideas": {"type": "ARRAY", "items": {"type": "STRING"}},
    "chapters": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "title": {"type": "STRING"}, "goals": {"type": "ARRAY", "items": {"type": "STRING"}},
        "summary": {"type": "STRING"}}, "required": ["title", "goals", "summary"]}}},
    "required": ["title", "chapters"], "propertyOrdering": ["level", "title", "key_ideas", "chapters"]}


def lecture_shape(minutes: int) -> tuple[int, int]:
    """(chapters, scenes per chapter) for a lecture of about `minutes` (a scene is about 30 seconds)."""
    minutes = max(5, min(int(minutes or 20), 90))
    chapters = max(3, min(12, round(minutes / 4)))
    per = max(4, min(10, round(minutes * 2 / chapters)))
    return chapters, per


def _make_lecture(job: dict) -> dict:
    """Long lecture: outline it as chapters, then plan (and fact-check) each chapter in detail, in parallel."""
    minutes = job.get("minutes") or 20
    n, per = lecture_shape(minutes)
    level = job.get("level") or config.STUDENT_LEVEL
    rule = (f"the student is at this level: {level}." if level and level.lower() != "auto" else
            "infer it from the question; name it, e.g. \"university\".")
    _update(job, stage="outline")
    lecture = None
    for attempt in range(3):
        raw = llm.complete(prompts.LECTURE_SYSTEM.replace("{level_rule}", rule) + prompts.language_rule(),
                           prompts.lecture_user(job["question"], n, minutes, job["history"]), temperature=0.5,
                           code=True, json_mode=LECTURE_SCHEMA if config.LLM_PROVIDER == "gemini" else True)
        try:
            raw = raw.strip()
            lecture = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
            lecture["chapters"] = [c for c in lecture.get("chapters", []) if c.get("title")][:12]
            if lecture["chapters"]:
                break
        except ValueError as e:
            _log(job, f"lecture outline attempt {attempt + 1} unusable: {e}")
        lecture = None
    if not lecture:
        raise llm.LLMError("The AI couldn't plan this lecture. Try again, maybe with a clearer topic.")
    _log(job, f"lecture: {len(lecture['chapters'])} chapters x {per} scenes")
    _update(job, title=lecture["title"], stage=f"chapters 0/{len(lecture['chapters'])}",
            plan={"level": lecture.get("level", ""), "key_ideas": lecture.get("key_ideas", []),
                  "chapters": lecture["chapters"]})
    system = prompts.storyboard_system(lecture.get("level") or level, "chapter")
    check = config.FACT_CHECK.lower() not in ("off", "0", "no")
    done = [0]

    def plan_chapter(ci: int) -> dict:
        user = prompts.chapter_user(job["question"], lecture, ci, per)
        board = None
        for attempt in range(3):
            raw = llm.complete(system, user, temperature=0.6, code=True,
                               json_mode=STORYBOARD_SCHEMA if config.LLM_PROVIDER == "gemini" else True)
            try:
                board = _parse_storyboard(raw)
                if board["kind"] == "lesson":
                    break
            except (ValueError, llm.LLMError) as e:
                _log(job, f"chapter {ci + 1} attempt {attempt + 1} unusable: {e}")
            board = None
        if not board:
            raise llm.LLMError(f"The AI couldn't plan chapter {ci + 1}. Try again in a minute.")
        if check:
            board = _check_storyboard(job, board)
        with _lock:
            done[0] += 1
        _update(job, stage=f"chapters {done[0]}/{len(lecture['chapters'])}")
        return board

    with ThreadPoolExecutor(max_workers=3) as pool:
        boards = list(pool.map(plan_chapter, range(len(lecture["chapters"]))))
    scenes, corrections = [], []
    for ci, (c, b) in enumerate(zip(lecture["chapters"], boards)):
        c["worked_example"] = b.get("worked_example", "")
        for s in b["scenes"]:
            scenes.append({**s, "chapter": ci})
        corrections += [f"Chapter {ci + 1}: {x}" for x in b.get("corrections", [])]
    return {"kind": "lesson", "title": lecture["title"], "level": lecture.get("level", ""),
            "outline": [c["title"] for c in lecture["chapters"]], "key_ideas": lecture.get("key_ideas", []),
            "worked_example": "", "misconception": "", "chapters": lecture["chapters"],
            "corrections": corrections if check else None, "scenes": scenes}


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
            "outline": board.get("outline", []), "key_ideas": board.get("key_ideas", []),
            "worked_example": board.get("worked_example", ""),
            "misconception": board.get("misconception", ""), "scenes": scenes[:12]}
