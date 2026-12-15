# Explainer Buddy

A voice tutor that lives on your screen. Ask about whatever you're looking at (homework, a PDF, a graph,
a website) and its cursor flies to each part, circles and underlines it and writes notes while it explains
out loud. For bigger topics it can also make animated explainer videos, from a one-minute answer to a
full lecture in chapters, generated on the spot.

![The buddy explaining a homework problem: its cursor points at each step, underlines it and adds notes](docs/screenshots/screen-explain.png)

## How this was built

Built with AI coding tools. I designed the features and user experience, and I'm now learning Python to understand and extend the code.

## Screenshots

| | |
|---|---|
| ![Video Studio playing a lecture, with chapters](docs/screenshots/studio-lecture.png) | ![Editing a lecture's scenes, grouped by chapter](docs/screenshots/studio-scenes.png) |
| **Video Studio:** a 10-minute lecture on vaccines, made in chapters. The bar under the video shows every scene; gaps mark chapters. | **Edit any scene** (what's said, what's drawn), reorder or remove scenes, or **↻ Redo** one with a change request. |
| ![Starting a new video](docs/screenshots/studio-new.png) | ![The Library](docs/screenshots/library.png) |
| **New video:** type or say a topic, then pick level, length (up to a 60-minute lecture) and voice. | **Library:** every lesson and screen explanation, with search, rename, export and delete. |
| ![Live Tutor tab](docs/screenshots/live-tutor.png) | ![Settings](docs/screenshots/settings.png) |
| **Live Tutor:** ask about your screen; past explanations are saved and can be turned into videos. | **Settings:** language, level, fact check, sandbox, microphone test, natural voices. |

## At a glance

**Screen mode:**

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

It's a small suite, all in one **Studio** window (plus the floating bubble for quick questions):

| Tab | What it does |
|---|---|
| 🖥️ **Live Tutor** | Ask about your screen. Every explanation is saved, and **🎬 Make video** turns one into a video: the screenshot, the cursor flying, the marks, notes and voice |
| 🎬 **Video Studio** | Type or say a topic, pick level / length / voice, or make a **long lecture** (10–60 min, in chapters, with chapter markers in the MP4). **Plan first** to edit the scenes (what's said, what's drawn, order), then draw. **↻ Redo** any scene with a change request like "make the labels bigger" |
| 📚 **Library** | Every video, with thumbnails, search, rename, delete, and export (MP4 + subtitles) |
| ⚙️ **Settings** | API keys, language, student level, lesson length, picture quality, fact check, sandbox, microphone (with a test), speech model, natural and standard voices (one-click download), screen permission status |

Every lesson is **fact-checked** by a second AI pass before drawing (numbers in the pictures are pinned to the
worked example). Works in **other languages** (Hindi, Spanish, French, German, Italian, Portuguese…).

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
- Say **"make me a video about…"** for an animated video lesson. It opens in the Studio.
- **Ctrl+Shift+Space** does the same from anywhere.
- **Right-click the bubble** for *Open Studio*, *Make a video*, *Library*, *Past screen explanations*,
  *Settings*, *How to use* and *Quit*. Opening the app again from the menu shows the Library.
- **Video Studio:** **✨ Make video** plans and draws straight away; **📝 Plan first** lets you edit the scenes
  before anything is drawn. After drawing, edit any scene and press **🎬 Draw** again: only changed scenes
  are redrawn, and reordering or removing scenes just re-joins the video. Click the bars under the video
  to jump between scenes; **CC** toggles captions; **⬇ MP4 / ⬇ Subtitles** export.
- Starting a new video from a finished one offers **Follow up on "…"**, so the next video builds on the last.

Tips for good videos: be specific ("how do I add fractions with different denominators?"), and ask for
what you want ("…with a table", "…explain it for a 10-year-old").

**Long lectures:** a 20-minute lecture is about 40 scenes. It's planned in about a minute, the first scene
plays after about a minute more, and the whole thing takes roughly 15–25 minutes to draw (3 scenes at a
time; more with `PARALLEL_SCENES`). On the free Gemini tier, a long lecture uses a big share of the day's
free requests; if the AI is "too busy", wait and press **🎬 Draw** again: finished scenes are kept.

## Settings

Most settings are in the Studio's **⚙️ Settings** tab. They're saved in `.env`, which you can also edit by hand:

| Setting | What it does |
|---|---|
| `GEMINI_API_KEY` | Your free key from Google AI Studio |
| `STUDENT_LEVEL` | `auto` (judged from each question), or e.g. `age 10`, `high school`, `university` |
| `LESSON_LENGTH` | `auto`, `short` (3–5 scenes), `full` (8–12 scenes, the whole topic) or `lecture` (chapters; length picked in the Studio) |
| `PIPER_VOICE` | Narrator voice (download more in Settings; `kokoro:af_heart` etc. are the natural voices) |
| `LANGUAGE_NAME` | Language to speak, write and listen in (default `English`) |
| `FACT_CHECK` | `on` (default): re-check numbers and facts before drawing; `off` starts ~15 s sooner |
| `SANDBOX` | `on` (default): render AI code with bubblewrap, no network, read-only system |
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
| `server/app.py` | Local web server the app talks to (only the app's own pages may call it). See `/docs` |
| `server/pipeline.py` | Videos as editable projects: plan → edit → draw scenes in parallel → join, subtitles, thumbnail; redo one scene |
| `server/screen_video.py` | Turns a saved screen explanation into a video (fixed Manim scene over the screenshot + the voice) |
| `server/prompts.py` | The teaching prompt and the Manim coding rules given to the AI |
| `server/render.py` | Safety-checks the AI's code, renders it, sends errors back to the AI to fix, adds the voice |
| `server/manim_kit/kit.py` | Visual style, building blocks (flows, cycles, timelines…) and the automatic layout checker |
| `server/tutor.py` | Live screen tutor: screenshot + question → steps with what to say, where to point, marks and notes |
| `desktop/screenshot.py` | Silent screenshots through the desktop portal (after the one-time permission) |
| `desktop/gnome-extension/` | Tiny GNOME Shell extension that reports the mouse position so the buddy can follow it |
| `desktop/overlay.html` | Full-screen click-through layer: the buddy cursor (curved flights), hand-drawn marks, notes, captions |
| `server/speech.py` | Whisper (voice → text) and Piper (text → voice), both offline |
| `server/llm.py` | One interface over Gemini / Groq / OpenRouter / Ollama, switching models when one is busy |
| `desktop/studio.*` | The Studio window: Live Tutor, Video Studio, Library, Settings, Help |
| `desktop/` | Electron app: floating bubble, overlay, Studio |

If a scene's code fails three times, that scene becomes a simple text slide so the video always finishes.

## For developers

- Tests: `.venv/bin/pip install pytest httpx && .venv/bin/python -m pytest -q` (also run on GitHub for every push).

- Run from a terminal to see the live log: `cd desktop && npm start`.
  From the app menu, logs go to `logs/app.log` and `logs/server.log`.
- Screen explanations are saved in `jobs/live/<id>/` (`screen.jpg` + `answer.json`).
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
Then it runs inside a **bubblewrap sandbox** (`sudo apt install bubblewrap` if it's missing): no network,
the system and this app are read-only, and it can only write to its own scene folder. Keep the server on
`127.0.0.1` and don't expose it to the internet.

## Known limitations

- The AI sometimes draws a wrong number or a cramped scene; check important facts.
- Free-tier limits: a long lesson uses 12–20 AI requests, and Google caps requests per minute and per day.
- The app runs through XWayland so it can draw over the screen.
- Without `enable-screen-features.sh`, it explains the main monitor only and asks to share the screen each launch.
