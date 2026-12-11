# Explainer Buddy

A voice tutor that lives on your screen. Ask about whatever you're looking at (homework, a PDF, a graph,
a website) and its cursor flies to each part, circles and underlines it and writes notes while it explains
out loud. For bigger topics it can also make a short animated explainer video, generated on the spot.

```
 student asks (voice) ─▶ Whisper (local) ─┐
 screenshot of the screen ────────────────┴─▶ Gemini: steps = { what to say, where to point, circle/underline/box, note }
                                                        │
        overlay: buddy cursor flies to each target, draws the mark and note ◀── Piper voice, one sentence at a time
```

**Video mode:**

```
 student speaks ─▶ Whisper (local) ─▶ AI plans the lesson ─▶ AI writes Manim code for each scene
                                                                      │
  player streams scenes ◀── ffmpeg joins voice + video ◀── Manim renders (errors and overlaps auto-fixed)
                                                       ▲
                                   Piper (local) reads the narration aloud
```

- **Explains your screen.** Points at the exact symbol, line or chart it's talking about, step by step, and
  adds the missing steps as handwritten notes. Starts talking about 4–6 seconds after you finish asking.
- **Any subject.** Maths, science, history, geography, how things work.
- **Teaches the real thing.** The AI first outlines the whole topic, works one example through with checked
  numbers, then writes scenes that use the subject's real notation, at a level matched to the question.
- **Fast to start.** The first scene plays after about 20–30 seconds; the rest are drawn while you watch.
- **Free.** Speech-to-text and text-to-speech run on your computer; the AI uses Google Gemini's free tier.

## Requirements

- **Ubuntu** (tested on 26.04; 24.04+ should work) or another Debian-based Linux with GNOME
- **Node.js 18+** and npm
- About **3 GB** of disk space (LaTeX, Python packages, Electron, voice model)
- A free **Google Gemini API key**: get one at <https://aistudio.google.com/apikey>
- Internet access (for the AI)

## Install

```bash
git clone https://github.com/Suhani2826/bayes.git
cd bayes
./install.sh
```

The installer:

1. installs missing system packages (asks before using `sudo apt`): Cairo/Pango, ffmpeg, LaTeX, Node.js
2. creates a Python environment in `.venv` and installs the packages in `requirements.txt`
3. downloads the narration voice (~60 MB) into `models/`
4. installs the desktop app (Electron) into `desktop/node_modules`
5. asks for your Gemini API key and saves it in `.env`
6. adds **Explainer Buddy** to your app menu
7. on Ubuntu 24.04+, offers to add a small AppArmor profile (needs `sudo`), without which Ubuntu blocks the
   app's security sandbox and it won't open from the menu
8. offers to set up the **Ctrl+Shift+Space** shortcut (GNOME)

It's safe to run again: it skips anything already done.

<details>
<summary>Manual install (other distros, or if you prefer)</summary>

```bash
sudo apt install -y python3-venv python3-dev build-essential pkg-config libcairo2-dev libpango1.0-dev \
                    ffmpeg texlive texlive-latex-extra dvisvgm nodejs npm
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
mkdir -p models/piper && .venv/bin/python -m piper.download_voices --download-dir models/piper en_US-lessac-medium
(cd desktop && npm install)
cp .env.example .env      # then put your key after GEMINI_API_KEY=
cd desktop && npm start
```
</details>

## Use

Open **Explainer Buddy** from your app menu. A blue bubble appears in the bottom-right corner.

- **Click the bubble** (it turns orange) and ask about what's on your screen. Just stop talking when you're
  done: it notices the pause. Click the bubble while it's talking to interrupt and ask something else.
- **Screen-buddy mode (recommended on GNOME):** run `./enable-screen-features.sh` once, then log out and in.
  It lets the buddy take screenshots without asking (all monitors), and installs a tiny GNOME extension so the
  buddy's cursor follows your mouse. Undo any time with `./enable-screen-features.sh --undo`.
  Without it, Ubuntu asks which screen to share each time the app starts, and the buddy waits by the bubble.
- Say **"make me a video about…"** (or use the video window) for an animated video lesson.
- **Ctrl+Shift+Space** does the same from anywhere.
- **Right-click the bubble** for *Type a question*, *My videos*, *How to use* and *Quit*.
- In the video window: click the bars under the video to jump between parts, **↺ Replay**,
  **⬇ Save video**, **📚 My videos**, and **? How to use** (a guide written for students).
- Ask a follow-up like *"wait, why?"* and the next video builds on the last one.

Tips for good videos: be specific ("how do I add fractions with different denominators?"), and ask for
what you want ("…with a table", "…explain it for a 10-year-old").

## Settings (`.env`)

| Setting | What it does |
|---|---|
| `GEMINI_API_KEY` | Your free key from Google AI Studio |
| `STUDENT_LEVEL` | `auto` (judged from each question), or e.g. `age 10`, `high school`, `university` |
| `GEMINI_CODE_MODEL` | Model that plans lessons and writes animation code (default `gemini-3-flash-preview`) |
| `GEMINI_MODEL` | Faster model used when the main one is busy (default `gemini-3.5-flash-lite`) |
| `GEMINI_BACKUP_MODELS` | More models to switch to when the free tier is busy (each has its own quota) |
| `LLM_PROVIDER` | `gemini` (default), `groq`, `openrouter` or `ollama` |
| `MANIM_QUALITY` | `l` 480p (fastest), `m` 720p (default), `h` 1080p (slow) |
| `WHISPER_MODEL` | `tiny.en`, `base.en` (default), `small.en` (better for young voices, slower) |
| `PARALLEL_SCENES` | Scenes drawn at once (default 3) |

Google renames and retires models often. If you see a "404 … model not found" error, pick current
names from the model list in Google AI Studio.

## How it works

| File | Job |
|---|---|
| `server/app.py` | Local web server the app talks to: `POST /ask`, `GET /jobs`, `GET /jobs/{id}`, `/media/...` |
| `server/pipeline.py` | One question → lesson plan → scenes in parallel → final video |
| `server/prompts.py` | The teaching prompt and the Manim coding rules given to the AI |
| `server/render.py` | Safety-checks the AI's code, renders it, sends errors back to the AI to fix, adds the voice |
| `server/manim_kit/kit.py` | Visual style, building blocks (flows, cycles, timelines…) and the automatic layout checker |
| `server/tutor.py` | Live screen tutor: screenshot + question → steps with what to say, where to point, marks and notes |
| `desktop/screenshot.py` | Silent screenshots through the desktop portal (after the one-time permission) |
| `desktop/gnome-extension/` | Tiny GNOME Shell extension that reports the mouse position so the buddy can follow it |
| `desktop/overlay.html` | Full-screen click-through layer: the buddy cursor (curved flights), hand-drawn marks, notes, captions |
| `server/speech.py` | Whisper (voice → text) and Piper (text → voice), both offline |
| `server/llm.py` | One interface over Gemini / Groq / OpenRouter / Ollama, switching models when one is busy |
| `desktop/` | Electron app: floating bubble, video player, My videos, help |

If a scene's code fails three times, that scene becomes a simple text slide so the video always finishes.

## For developers

- Run from a terminal to see the live log: `cd desktop && npm start`.
  From the app menu, logs go to `logs/app.log` and `logs/server.log`.
- Every video gets a folder `jobs/<id>/` with the lesson plan (`storyboard.json`), the AI's code
  (`sceneN.py`), errors from failed attempts (`sceneN_errorK.txt`), audio and the final `video.mp4`.
- API docs while running: <http://127.0.0.1:8765/docs>. Health check: <http://127.0.0.1:8765/health>.
- Re-render one scene by hand:
  ```bash
  cd jobs/<id>
  PYTHONPATH=../../server/manim_kit ../../.venv/bin/python -m manim -ql -p scene3.py Scene3
  ```

## Safety note

The AI writes Python code that runs on your computer. Before anything runs, `render.py` blocks imports
other than manim/numpy/math, file access, `eval`/`exec` and similar, and each render has a time limit.
That's a guard rail, not a full sandbox: keep the server on `127.0.0.1` and don't expose it to the internet.

## Known limitations

- The AI sometimes draws a wrong number or a cramped scene; check important facts.
- Free-tier limits: a long lesson uses 12–20 AI requests, and Google caps requests per minute and per day.
- The app runs through XWayland so it can draw over the screen.
- Without `enable-screen-features.sh`, it explains the main monitor only and asks to share the screen each launch.
