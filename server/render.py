"""Turn AI-written Manim code into an MP4 with narration, fixing errors automatically."""
import ast
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

from . import config, llm, prompts

KIT_DIR = Path(__file__).resolve().parent / "manim_kit"
ALLOWED_IMPORTS = {"manim", "kit", "numpy", "math", "random", "itertools", "functools"}
FORBIDDEN_CALLS = {"open", "exec", "eval", "compile", "__import__", "input", "breakpoint",
                   "globals", "locals", "vars", "getattr", "setattr", "delattr", "SVGMobject",
                   "ImageMobject", "Code"}


class RenderFailed(RuntimeError):
    pass


def extract_code(reply: str) -> str:
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", reply, re.S)
    code = m.group(1) if m else reply
    start = code.find("from manim import")
    return (code[start:] if start > 0 else code).strip() + "\n"


def check_code(code: str, class_name: str) -> str | None:
    """Return an error message if the AI's code is broken or does something unsafe, else None.

    This is a guard rail, not a full sandbox: it blocks file/system access the
    scene never needs, so a bad generation can't touch the rest of the machine.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"SyntaxError: {e}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    return f"Import of '{a.name}' is not allowed. Only manim, kit, numpy, math may be imported."
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                return f"Import from '{node.module}' is not allowed. Only manim, kit, numpy, math may be imported."
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            return f"Calling {node.func.id}() is not allowed in scenes."
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return f"Dunder attribute access ({node.attr}) is not allowed."
        elif isinstance(node, ast.Name) and node.id in ("os", "sys", "subprocess", "shutil", "pathlib"):
            return f"Use of '{node.id}' is not allowed."
    classes = [n.name for n in tree.body if isinstance(n, ast.ClassDef)]
    if class_name not in classes:
        return f"The scene class must be named {class_name}, found: {classes or 'none'}."
    return None


_bwrap_ok: bool | None = None


def sandboxed(cmd: list[str], work: Path) -> list[str]:
    """Wrap a render command in bubblewrap: no network, read-only system, writable only in its own folder.

    The AST check stops the obvious; this stops what it misses. Falls back to the plain command when
    bubblewrap isn't installed or not allowed (SANDBOX=off turns it off).
    """
    global _bwrap_ok
    if config.SANDBOX.lower() in ("off", "0", "no") or not shutil.which("bwrap"):
        return cmd
    base = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--tmpfs", str(Path.home()), "--ro-bind", str(config.ROOT), str(config.ROOT),
            "--bind", str(work), str(work), "--unshare-all", "--die-with-parent", "--new-session"]
    if _bwrap_ok is None:
        try:
            _bwrap_ok = subprocess.run(base + ["true"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _bwrap_ok = False
        if not _bwrap_ok:
            print("[render] bubblewrap sandbox not available, rendering without it")
    if not _bwrap_ok:
        return cmd
    # A venv's python must stay visible even if it lives under $HOME (hidden by the tmpfs above).
    exe = Path(sys.executable)
    extra = []
    for p in {exe.parent.parent, Path(sys.prefix), Path(sys.base_prefix)}:
        if str(p).startswith(str(Path.home())) and not str(p).startswith(str(config.ROOT)):
            extra += ["--ro-bind", str(p), str(p)]
    return base + extra + ["--setenv", "HOME", "/tmp"] + cmd


def run_manim(code: str, class_name: str, work: Path, strict_layout: bool = True) -> Path:
    """Render one scene. Returns the mp4 path or raises RenderFailed with the error text."""
    problem = check_code(code, class_name)
    if problem:
        raise RenderFailed(problem)
    src = work / f"{class_name.lower()}.py"
    src.write_text(code)
    media = work / "media" / class_name.lower()  # own folder per scene: parallel LaTeX runs collide otherwise
    env = {**os.environ, "PYTHONPATH": f"{KIT_DIR}{os.pathsep}{os.environ.get('PYTHONPATH', '')}",
           "KIT_STRICT_LAYOUT": "1" if strict_layout else "0"}
    cmd = [sys.executable, "-m", "manim", "render", f"-q{config.MANIM_QUALITY}", "--disable_caching",
           "--progress_bar", "none", "--media_dir", str(media), "-o", class_name, str(src), class_name]
    try:
        proc = subprocess.run(sandboxed(cmd, work), cwd=work, env=env, capture_output=True, text=True,
                              timeout=config.MANIM_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RenderFailed(f"Render took longer than {config.MANIM_TIMEOUT}s. Make the scene simpler "
                           "(fewer objects, no per-frame updaters on many objects).")
    if proc.returncode != 0:
        raise RenderFailed(_trim_error(proc.stderr or proc.stdout))
    found = sorted(media.glob(f"videos/**/{class_name}.mp4"), key=lambda p: p.stat().st_mtime)
    if not found:
        raise RenderFailed("Manim finished but produced no video. Did construct() play any animations?")
    return found[-1]


def _trim_error(text: str) -> str:
    """Keep the useful end of a traceback so the fix prompt stays small."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    lines = [l for l in text.splitlines() if l.strip() and not set(l.strip()) <= set("─│╭╮╰╯ ")]
    return "\n".join(lines[-40:])[-3500:]


def render_scene(storyboard: dict, index: int, duration: float, work: Path, log,
                 sid: int | None = None, instruction: str = "") -> Path:
    """Ask the AI for code, render it, and on failure feed the error back for a fix.

    index: position in the storyboard; sid: the scene's permanent id (names its files);
    instruction: an optional change request from the user ("make the matrix bigger").
    """
    class_name = f"Scene{sid if sid is not None else index + 1}"
    system = (prompts.SCENE_SYSTEM.replace("{class_name}", class_name)
              .replace("{duration:.1f}", f"{duration:.1f}"))
    if not config.english():
        system += (prompts.language_rule() + " LaTeX (Tex/MathTex) cannot show non-Latin letters: put words in "
                   "Text(...) and keep only the maths in MathTex.")
    user = prompts.scene_user(storyboard, index)
    if instruction:
        user += f"\n\nThe teacher asked for this change to the scene, follow it carefully:\n{instruction}"
    code = extract_code(llm.complete(system, user, temperature=0.4, code=True))
    last_error = ""
    for attempt in range(1, config.MAX_FIX_ATTEMPTS + 1):
        try:
            # Overlaps fail the render (so the AI fixes them) except on the last try,
            # where a slightly cramped scene beats a plain fallback slide.
            return run_manim(code, class_name, work, strict_layout=attempt < config.MAX_FIX_ATTEMPTS)
        except RenderFailed as e:
            last_error = str(e)
            log(f"scene {index + 1}: attempt {attempt} failed: {last_error.splitlines()[-1][:160]}")
            (work / f"{class_name.lower()}_error{attempt}.txt").write_text(last_error)
            if attempt < config.MAX_FIX_ATTEMPTS:
                code = extract_code(llm.complete(prompts.FIX_SYSTEM, prompts.fix_user(code, last_error),
                                                 temperature=0.2, code=True))
    log(f"scene {index + 1}: using simple fallback slide")
    return run_manim(_fallback_code(class_name, storyboard["scenes"][index]["narration"], duration), class_name, work,
                     strict_layout=False)


def _fallback_code(class_name: str, narration: str, duration: float) -> str:
    """A plain but guaranteed-to-work slide, used when every AI attempt fails."""
    wrapped = "\n".join(textwrap.wrap(narration, 42)[:7])
    return f'''from manim import *
from kit import *

class {class_name}(Scene):
    def construct(self):
        t = body_text({wrapped!r}, font_size=30)
        self.play(Write(t), run_time=min(3, {duration:.1f} / 3))
        self.wait(max(0.5, {duration:.1f} - min(3, {duration:.1f} / 3)))
'''


def media_duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    return float(out.stdout.strip() or 0)


def mux(video: Path, audio: Path, out: Path) -> Path:
    """Combine animation and narration. Whichever is shorter is padded (freeze last frame / silence)."""
    v, a = media_duration(video), media_duration(audio)
    total = max(v, a + 0.6)
    filt = (f"[0:v]tpad=stop_mode=clone:stop_duration={max(0, total - v):.3f}[v];"
            f"[1:a]apad=whole_dur={total:.3f}[a]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(audio),
                    "-filter_complex", filt, "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
                    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(out)],
                   check=True)
    return out


def concat(parts: list[Path], out: Path, subtitles: Path | None = None,
           chapters: list[tuple[str, float, float]] | None = None) -> Path:
    """Join scene clips into one video, with an optional (switchable) subtitle track and chapter markers
    (title, start s, end s) that video players show for jumping around a long lecture."""
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    tmp = out.with_name(out.stem + ".tmp.mp4")
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    maps = ["-map", "0:v", "-map", "0:a"]
    n = 1
    if subtitles and subtitles.exists():
        cmd += ["-i", str(subtitles)]
        maps += ["-map", f"{n}:0", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng"]
        n += 1
    if chapters:
        meta = out.with_name("chapters.txt")
        esc = lambda t: "".join("\\" + ch if ch in "=;#\\\n" else ch for ch in t)
        meta.write_text(";FFMETADATA1\n" + "".join(
            f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(a * 1000)}\nEND={int(b * 1000)}\ntitle={esc(t)}\n"
            for t, a, b in chapters))
        cmd += ["-i", str(meta)]
        maps += ["-map_chapters", str(n)]
        n += 1
    cmd += maps + ["-c:v", "copy", "-c:a", "copy"]
    subprocess.run(cmd + ["-movflags", "+faststart", str(tmp)], check=True)
    tmp.replace(out)
    return out


def thumbnail(video: Path, out: Path) -> Path | None:
    """A frame from a third of the way in, for the Library."""
    try:
        d = media_duration(video)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{d * 0.33:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", "scale=480:-2", "-q:v", "4", str(out)], check=True)
        return out
    except (subprocess.CalledProcessError, ValueError):
        return None
