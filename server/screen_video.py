"""Turn a live screen explanation into a video: the screenshot, the buddy cursor flying to each
target, hand-drawn marks, notes, captions and the narration, timed exactly like the live version.

The Manim scene below is fixed code (not AI-written), driven by a JSON file of steps and timings.
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

from . import config, render, speech, tutor

FLY, MARK, NOTE = 0.9, 0.5, 0.3   # seconds per step for the cursor flight, drawing the mark, the note
INTRO, OUTRO = 0.6, 1.4

SCENE = r'''
import json, os
from manim import *

D = json.load(open(os.environ["SCREEN_VIDEO_DATA"]))
config.background_color = "#0b0d12"
PEN, DARK, NOTE_BG, NOTE_INK, CAP_BG = "#fcd34d", "#0a0c14", "#fde68a", "#1a1300", "#1e63c8"

class ScreenExplain(Scene):
    def construct(self):
        img = ImageMobject(D["screen"])
        img.scale_to_fit_width(config.frame_width)
        if img.height > config.frame_height:
            img.scale_to_fit_height(config.frame_height)
        ul, W, H = img.get_corner(UL), img.width, img.height
        P = lambda nx, ny: ul + np.array([nx / 1000 * W, -ny / 1000 * H, 0])
        fw, fh = config.frame_width / 2 - 0.15, config.frame_height / 2 - 0.15

        # Buddy cursor; its first vertex is the tip.
        cur = Polygon([0, 0, 0], [0.54, -0.22, 0], [0.28, -0.28, 0], [0.2, -0.54, 0],
                      fill_color="#3b9cff", fill_opacity=1, stroke_color=WHITE, stroke_width=3)
        home = P(900, 860)
        cur.shift(home - cur.get_vertices()[0])
        self.play(FadeIn(img), FadeIn(cur), run_time=D["intro"])

        def fly_to(target):
            start = cur.get_vertices()[0].copy()
            d = target - start
            dist = np.linalg.norm(d[:2]) or 1
            normal = np.array([-d[1], d[0], 0]) / dist
            ctrl = (start + target) / 2 + normal * min(dist * 0.2, 0.9)
            if ctrl[1] < min(start[1], target[1]):
                ctrl = (start + target) / 2 - normal * min(dist * 0.2, 0.9)   # arc upwards
            def upd(m, a):
                t = smooth(a)
                p = (1 - t) ** 2 * start + 2 * (1 - t) * t * ctrl + t ** 2 * target
                m.shift(p - m.get_vertices()[0])
            return UpdateFromAlphaFunc(cur, upd)

        def pen(mob, width):
            under = mob.copy().set_stroke(DARK, width=width + 5, opacity=0.5)
            mob.set_stroke(PEN, width=width)
            return VGroup(under, mob)

        drawn, caption = [], None
        for s in D["steps"]:
            anims = [m.animate.set_opacity(0.35) for m in drawn]
            # caption bar at the bottom
            cap_text = Text(s["caption"], font_size=22, color=WHITE, line_spacing=1.1)
            if cap_text.width > 12.6:
                cap_text.scale_to_fit_width(12.6)
            cap_bg = RoundedRectangle(corner_radius=0.15, width=cap_text.width + 0.5, height=cap_text.height + 0.35,
                                      fill_color=CAP_BG, fill_opacity=0.92, stroke_width=0)
            new_cap = VGroup(cap_bg, cap_text).to_edge(DOWN, buff=0.2)
            cap_text.move_to(cap_bg)
            anims.append(FadeIn(new_cap, run_time=0.3))
            if caption is not None:
                anims.append(FadeOut(caption, run_time=0.3))
            caption = new_cap

            box = s["box"]
            if box:
                x0, y0 = P(box[1], box[0])[:2]
                x1, y1 = P(box[3], box[2])[:2]
                c = np.array([(x0 + x1) / 2, (y0 + y1) / 2, 0])
                w, h = max(abs(x1 - x0), 0.1), max(abs(y0 - y1), 0.1)
                bottom_right = np.array([max(x0, x1), min(y0, y1), 0])
                target = np.clip(bottom_right + np.array([0.05, -0.05, 0]), [-fw, -fh, 0], [fw, fh, 0])
            else:
                target = home
            anims.append(fly_to(target))
            self.play(*anims, run_time=D["fly"])
            spent = D["fly"]

            if box and s["mark"] in ("circle", "underline", "box"):
                if s["mark"] == "circle":
                    shape = pen(Ellipse(width=w + 0.35, height=h + 0.28).move_to(c), 5)
                elif s["mark"] == "underline":
                    y = min(y0, y1) - 0.07
                    shape = pen(Line([min(x0, x1) - 0.05, y, 0], [max(x0, x1) + 0.08, y, 0]), 6)
                else:
                    shape = pen(RoundedRectangle(corner_radius=0.08, width=w + 0.25, height=h + 0.25).move_to(c), 5)
                self.play(Create(shape), run_time=D["mark"])
                drawn.append(shape)
                spent += D["mark"]

            if s["note"]:
                t = Text(s["note"], font_size=24, color=NOTE_INK, weight=BOLD)
                if t.width > 5:
                    t.scale_to_fit_width(5)
                bg = RoundedRectangle(corner_radius=0.1, width=t.width + 0.35, height=t.height + 0.25,
                                      fill_color=NOTE_BG, fill_opacity=1, stroke_width=0)
                note = VGroup(bg, t)
                t.move_to(bg)
                if box:
                    right_x = max(x0, x1) + 0.35 + note.width / 2
                    left_x = min(x0, x1) - 0.35 - note.width / 2
                    if right_x + note.width / 2 < fw:
                        note.move_to([right_x, c[1], 0])
                    elif left_x - note.width / 2 > -fw:
                        note.move_to([left_x, c[1], 0])
                    else:
                        note.move_to([c[0], min(y0, y1) - 0.3 - note.height / 2, 0])
                else:
                    note.to_corner(UR, buff=0.4).shift(DOWN * 0.7 * len([d for d in drawn if getattr(d, "is_note", False)]))
                note.is_note = True
                note.move_to(np.clip(note.get_center(), [-fw + note.width / 2, -fh + note.height / 2 + 0.9, 0],
                                     [fw - note.width / 2, fh - note.height / 2, 0]))
                note.rotate(-0.025)
                self.play(FadeIn(note, scale=0.7), run_time=D["note"])
                drawn.append(note)
                spent += D["note"]
            self.wait(max(0.1, s["dur"] - spent))

        fade = [FadeOut(m) for m in drawn] + ([FadeOut(caption)] if caption else []) + [fly_to(home)]
        self.play(*fade, run_time=0.8)
        self.wait(D["outro"] - 0.8)
'''


def render_explanation(eid: str, work: Path, voice: str = "") -> tuple[Path, Path]:
    """Render explanation `eid` into work/scene1_final.mp4 (+ subtitles). Returns (video, srt)."""
    r = tutor.get(eid)
    if not r:
        raise KeyError(eid)
    screen = tutor.LIVE_DIR / eid / "screen.jpg"
    if not screen.exists():
        raise ValueError("This explanation has no screenshot to turn into a video.")
    voice = voice or r.get("voice") or config.PIPER_VOICE
    work.mkdir(parents=True, exist_ok=True)

    steps, t = [], INTRO
    for s in r["steps"]:
        wav = tutor.speak_cached(s["say"], voice)
        dur = max(speech_len(wav) + 0.5, FLY + MARK + NOTE + 0.4)
        steps.append({"say": s["say"], "box": s["box_2d"] if len(s.get("box_2d", [])) == 4 else None,
                      "mark": s.get("mark", "point"), "note": (s.get("note") or "").replace(" * ", " × "), "wav": str(wav),
                      "start": t, "dur": dur, "caption": "\n".join(textwrap.wrap(s["say"], 78)[:3])})
        t += dur
    total = t + OUTRO
    data = {"screen": str(screen), "steps": steps, "intro": INTRO, "outro": OUTRO,
            "fly": FLY, "mark": MARK, "note": NOTE}
    (work / "screen_video.json").write_text(json.dumps(data, indent=2))
    (work / "screen_scene.py").write_text(SCENE)

    media = work / "media"
    env = {**os.environ, "SCREEN_VIDEO_DATA": str(work / "screen_video.json")}
    proc = subprocess.run(render.sandboxed([sys.executable, "-m", "manim", "render", f"-q{config.MANIM_QUALITY}",
                           "--disable_caching", "--progress_bar", "none", "--media_dir", str(media), "-o",
                           "ScreenExplain", str(work / "screen_scene.py"), "ScreenExplain"], work),
                          cwd=work, env=env, capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError("Rendering the screen video failed:\n" + (proc.stderr or proc.stdout)[-1500:])
    silent = sorted(media.glob("videos/**/ScreenExplain.mp4"), key=lambda p: p.stat().st_mtime)[-1]

    # Narration: each step's voice starts exactly when that step starts.
    out = work / "scene1_final.mp4"
    inputs, filters = ["-i", str(silent)], []
    for i, s in enumerate(steps, start=1):
        inputs += ["-i", s["wav"]]
        ms = int(s["start"] * 1000)
        filters.append(f"[{i}:a]adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(1, len(steps) + 1))
    filters.append(f"{mix}amix=inputs={len(steps)}:normalize=0,apad=whole_dur={total:.3f}[a]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", ";".join(filters),
                    "-map", "0:v", "-map", "[a]", "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "veryfast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)],
                   check=True)

    srt = work / "video.srt"
    from .pipeline import _ts
    srt.write_text("\n".join(f"{i}\n{_ts(s['start'])} --> {_ts(s['start'] + s['dur'] - 0.2)}\n{s['say']}\n"
                             for i, s in enumerate(steps, start=1)))
    return out, srt


def speech_len(wav: Path) -> float:
    import wave
    with wave.open(str(wav), "rb") as wf:
        return wf.getnframes() / wf.getframerate()


def start_job(eid: str, voice: str = "") -> dict:
    """Make a Library project (kind "screen") from a saved explanation and render it in the background."""
    import shutil, threading, time, traceback, uuid
    from . import pipeline as P
    r = tutor.get(eid)
    if not r:
        raise KeyError(eid)
    job_id = uuid.uuid4().hex[:10]
    work = config.JOBS_DIR / job_id
    work.mkdir(parents=True)
    title = r.get("question", "").strip().rstrip("?") or "Screen explanation"
    job = {"id": job_id, "kind": "screen", "source": eid, "status": "drawing", "question": r.get("question", ""),
           "title": title[:80], "scenes": [{"sid": 1, "narration": " ".join(s["say"] for s in r["steps"]),
                                            "visual": "The screen, with the cursor pointing things out",
                                            "status": "drawing", "url": None, "duration": None}],
           "plan": {}, "next_sid": 2, "level": "", "length": "", "voice": voice or r.get("voice", ""),
           "video_url": None, "srt_url": None, "thumb_url": None, "error": None, "log": [], "history": [],
           "created": time.time(), "updated": time.time()}
    with P._lock:
        P._jobs[job_id] = job
        P._busy.add(job_id)
    P._save(job)

    def work_fn():
        try:
            config.refresh()
            mp4, srt = render_explanation(eid, work, job["voice"])
            shutil.copyfile(mp4, work / "video.mp4")
            render.thumbnail(work / "video.mp4", work / "thumb.jpg")
            v = int(time.time())
            P._set_scene(job, 1, status="ready", url=f"/media/{job_id}/{mp4.name}?v={v}",
                         duration=render.media_duration(mp4))
            P._update(job, status="done", video_url=f"/media/{job_id}/video.mp4?v={v}",
                      srt_url=f"/media/{job_id}/video.srt?v={v}", thumb_url=f"/media/{job_id}/thumb.jpg?v={v}")
        except Exception as e:
            traceback.print_exc()
            P._set_scene(job, 1, status="failed")
            P._update(job, status="error", error=f"{type(e).__name__}: {e}")
        finally:
            with P._lock:
                P._busy.discard(job_id)

    threading.Thread(target=work_fn, daemon=True).start()
    return P.get(job_id)
