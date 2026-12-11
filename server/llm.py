"""One `complete()` function that talks to whichever free AI provider is configured.

Gemini uses its own REST API; Groq, OpenRouter and Ollama all speak the OpenAI
chat-completions format, so they share one code path.
"""
import base64
import threading
import time

import httpx

from . import config


class LLMError(RuntimeError):
    pass


REQUEST_TIMEOUT = 60      # seconds before giving up on one request
TOTAL_DEADLINE = 150      # seconds before giving up on a call entirely

# Free tiers limit requests per minute *per model*. When a model says "busy", we park it
# for a little while and use the next model instead of sleeping.
_cooldown: dict[str, float] = {}
_cool_lock = threading.Lock()


def _park(model: str, seconds: float):
    with _cool_lock:
        _cooldown[model] = time.time() + seconds


def _gemini_models(code: bool) -> list[str]:
    first = config.GEMINI_CODE_MODEL if (code and config.GEMINI_CODE_MODEL) else config.GEMINI_MODEL
    backups = [m.strip() for m in config.GEMINI_BACKUP_MODELS.split(",") if m.strip()]
    return list(dict.fromkeys([first, config.GEMINI_MODEL, *backups]))  # in order, no duplicates


def complete(system: str, user: str, *, json_mode: bool | dict = False, temperature: float = 0.6,
             code: bool = False, images: list[tuple[str, bytes]] | None = None) -> str:
    """Ask the AI. code=True prefers the stronger model (Gemini only) for planning and animation code."""
    provider = config.LLM_PROVIDER
    if provider in ("groq", "openrouter", "ollama"):
        return _with_waits(lambda: _openai_compatible(provider, system, user, json_mode, temperature, images))
    if provider != "gemini":
        raise LLMError(f"Unknown LLM_PROVIDER '{provider}'")

    models = _gemini_models(code)
    deadline = time.time() + TOTAL_DEADLINE
    last_error = None
    while time.time() < deadline:
        now = time.time()
        with _cool_lock:
            ready = [m for m in models if _cooldown.get(m, 0) <= now]
            soonest = min(_cooldown.get(m, 0) for m in models)
        if not ready:  # every model is busy: wait for the first one to free up
            time.sleep(min(max(soonest - now, 1), 15))
            continue
        model = ready[0]
        try:
            return _gemini(system, user, json_mode, temperature, model, images)
        except _RateLimited as e:
            print(f"[llm] {model} busy, trying another model")
            _park(model, e.retry_after or 20)
        except httpx.TimeoutException:
            print(f"[llm] {model} too slow, trying another model")
            _park(model, 30)
        except LLMError as e:
            last_error = e
            if "API_KEY" in str(e) or "API key" in str(e):
                raise
            print(f"[llm] {model} failed ({str(e)[:80]}), trying another model")
            _park(model, 600 if " 404 " in f" {e} " or str(e).startswith("404") else 30)
    raise LLMError(f"The free AI is too busy right now. Wait a minute and try again. ({last_error or 'rate limited'})")


def _with_waits(call):
    """Non-Gemini providers: one model, so just wait politely when rate limited."""
    for attempt in range(5):
        try:
            return call()
        except _RateLimited as e:
            time.sleep(e.retry_after or min(30, 5 * 2**attempt))
    raise LLMError("The free AI is too busy right now. Wait a minute and try again.")


class _RateLimited(Exception):
    def __init__(self, retry_after: float | None):
        self.retry_after = retry_after


def _check(resp: httpx.Response) -> dict:
    if resp.status_code in (429, 503):
        ra = resp.headers.get("retry-after")
        raise _RateLimited(float(ra) if ra and ra.replace(".", "").isdigit() else None)
    if resp.status_code >= 400:
        raise LLMError(f"{resp.status_code} from AI provider: {resp.text[:500]}")
    return resp.json()


def _gemini(system, user, json_mode, temperature, model, images=None) -> str:
    if not config.GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY is not set. Get a free key at https://aistudio.google.com/apikey and put it in .env")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    gen = {"temperature": temperature}
    if json_mode:
        gen["responseMimeType"] = "application/json"
        if isinstance(json_mode, dict):  # a schema: Gemini then guarantees valid JSON in this shape
            gen["responseSchema"] = json_mode
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [
            *({"inline_data": {"mime_type": mime, "data": base64.b64encode(data).decode()}} for mime, data in images or []),
            {"text": user}]}],
        "generationConfig": gen,
    }
    resp = httpx.post(url, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY}, timeout=REQUEST_TIMEOUT)
    data = _check(resp)
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError):
        raise LLMError(f"Unexpected Gemini response: {str(data)[:500]}")
    # Skip "thought" parts some models return.
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


_OPENAI_ENDPOINTS = {
    "groq": ("https://api.groq.com/openai/v1", lambda: config.GROQ_API_KEY, lambda: config.GROQ_MODEL),
    "openrouter": ("https://openrouter.ai/api/v1", lambda: config.OPENROUTER_API_KEY, lambda: config.OPENROUTER_MODEL),
    "ollama": (None, lambda: "ollama", lambda: config.OLLAMA_MODEL),
}


def _openai_compatible(provider, system, user, json_mode, temperature, images=None) -> str:
    base, key_fn, model_fn = _OPENAI_ENDPOINTS[provider]
    base = base or config.OLLAMA_URL
    key = key_fn()
    if not key:
        raise LLMError(f"{provider.upper()}_API_KEY is not set in .env")
    body = {
        "model": model_fn(),
        "temperature": temperature,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": [
            *({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{base64.b64encode(data).decode()}"}}
              for mime, data in images or []),
            {"type": "text", "text": user}] if images else user}],
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    resp = httpx.post(f"{base}/chat/completions", json=body,
                      headers={"Authorization": f"Bearer {key}"}, timeout=REQUEST_TIMEOUT)
    data = _check(resp)
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError):
        raise LLMError(f"Unexpected response: {str(data)[:500]}")
