"""All settings come from environment variables (or a .env file in the project root)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# --- AI provider -----------------------------------------------------------
# gemini      -> Google AI Studio free tier (needs GEMINI_API_KEY)
# groq        -> Groq free tier, OpenAI-compatible (needs GROQ_API_KEY)
# openrouter  -> OpenRouter ":free" models (needs OPENROUTER_API_KEY)
# ollama      -> a model running locally with Ollama (no key)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")        # plans lessons, fixes code
GEMINI_CODE_MODEL = os.getenv("GEMINI_CODE_MODEL", "gemini-3-flash-preview")  # writes animation code
# Used when the models above are busy (each model has its own free-tier quota).
GEMINI_BACKUP_MODELS = os.getenv("GEMINI_BACKUP_MODELS", "gemini-3.1-flash-lite,gemini-flash-lite-latest")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "qwen/qwen3-coder:free")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/v1")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")

# Who the students are: "auto" (guess from each question), or e.g. "age 10", "high school", "university".
STUDENT_LEVEL = os.getenv("STUDENT_LEVEL", "auto")
# Video length: "auto" (the AI decides), "short" (3-5 scenes) or "full" (whole topic, 8-12 scenes)
LESSON_LENGTH = os.getenv("LESSON_LENGTH", "auto")

# --- Speech ----------------------------------------------------------------
LANGUAGE = os.getenv("LANGUAGE_NAME", "English")      # language the buddy speaks and writes in
FACT_CHECK = os.getenv("FACT_CHECK", "on")            # second AI pass that re-checks numbers and facts, writes the quiz
SANDBOX = os.getenv("SANDBOX", "on")                  # run AI-written code with no network and a read-only system
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "base.en")  # tiny.en is faster, small.en more accurate
PIPER_VOICE = os.getenv("PIPER_VOICE", "en_US-lessac-medium")
PIPER_DIR = ROOT / "models" / "piper"

# --- Video -----------------------------------------------------------------
# l = 480p15 (fastest), m = 720p30, h = 1080p60 (slow)
MANIM_QUALITY = os.getenv("MANIM_QUALITY", "m")
MANIM_TIMEOUT = int(os.getenv("MANIM_TIMEOUT", "180"))  # seconds per render attempt
MAX_FIX_ATTEMPTS = int(os.getenv("MAX_FIX_ATTEMPTS", "3"))
PARALLEL_SCENES = int(os.getenv("PARALLEL_SCENES", "3"))

JOBS_DIR = ROOT / "jobs"
JOBS_DIR.mkdir(exist_ok=True)



def refresh():
    """Re-read .env so a long-running server picks up keys/models saved after it started."""
    load_dotenv(ROOT / ".env", override=True)
    g = globals()
    for name in ("LLM_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_CODE_MODEL", "GEMINI_BACKUP_MODELS", "GROQ_API_KEY",
                 "GROQ_MODEL", "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OLLAMA_URL", "OLLAMA_MODEL", "STUDENT_LEVEL",
                 "LESSON_LENGTH", "PIPER_VOICE", "MANIM_QUALITY", "WHISPER_MODEL", "LANGUAGE_NAME", "FACT_CHECK", "SANDBOX"):
        if name in os.environ:
            g["LANGUAGE" if name == "LANGUAGE_NAME" else name] = (
                os.environ[name].lower() if name == "LLM_PROVIDER" else os.environ[name])




def english() -> bool:
    return LANGUAGE.strip().lower() in ("", "english")


HOST = os.getenv("HOST", "127.0.0.1")
PORT = int(os.getenv("PORT", "8765"))
