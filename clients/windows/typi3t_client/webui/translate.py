"""Translation and speech for the web shell.

Provider-agnostic on purpose: anything that speaks the OpenAI chat-completions
API works (OpenAI, Azure-style gateways, or a local Ollama at
``http://127.0.0.1:11434/v1``). The API key lives in Windows Credential
Manager through :mod:`.secrets`; ``translate.json`` only keeps the endpoint and
preferences. Text-to-speech uses the built-in Windows SAPI voice, so no extra
Python package or download is needed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

from ..config import config_dir
from .secrets import CredentialError, delete_secret, read_secret, write_secret

KEY_NAME = "translate-api-key"
MAX_TEXT_CHARS = 50_000
MAX_CHUNK_CHARS = 3_500
TTS_MAX_CHARS = 20_000
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TTS_ENGINES = ("sapi", "piper", "ava")

LANGUAGES: dict[str, str] = {
    "auto": "تشخیص خودکار",
    "fa": "فارسی",
    "en": "English",
    "ar": "العربية",
    "tr": "Türkçe",
    "de": "Deutsch",
    "fr": "Français",
    "es": "Español",
    "ru": "Русский",
    "zh": "中文",
}

# Names the model sees; keeping the English name avoids prompt-language drift.
LANGUAGE_NAMES = {
    "fa": "Persian (Farsi)",
    "en": "English",
    "ar": "Arabic",
    "tr": "Turkish",
    "de": "German",
    "fr": "French",
    "es": "Spanish",
    "ru": "Russian",
    "zh": "Chinese",
}

PROVIDERS: dict[str, dict[str, str]] = {
    "openai": {
        "label": "OpenAI (یا سازگار با کلید)",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "hint": "هر سرویسی که /v1/chat/completions دارد؛ کلید در Credential Manager.",
    },
    "ollama": {
        "label": "Ollama محلی",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "qwen2.5:7b",
        "hint": "Ollama را با یک مدل چندزبانه بالا بیاور؛ کلید لازم نیست.",
    },
    "custom": {
        "label": "سرویس سفارشی",
        "base_url": "",
        "model": "",
        "hint": "آدرس پایه و نام مدل دلخواه؛ مسیر /chat/completions خودکار اضافه می‌شود.",
    },
}


class TranslateError(RuntimeError):
    """A user-facing translation, settings or TTS problem."""


@dataclass
class TranslateSettings:
    provider: str = "openai"
    base_url: str = PROVIDERS["openai"]["base_url"]
    model: str = PROVIDERS["openai"]["model"]
    source: str = "auto"
    target: str = "fa"
    voice: str = ""
    tts_engine: str = "sapi"
    tts_speed: float = 1.0
    timeout: float = 60.0

    def to_dict(self) -> dict:
        return asdict(self)


def language_options() -> list[dict]:
    return [{"code": code, "label": label} for code, label in LANGUAGES.items()]


def provider_options() -> list[dict]:
    return [
        {
            "code": code,
            "label": preset["label"],
            "base_url": preset["base_url"],
            "model": preset["model"],
            "hint": preset["hint"],
        }
        for code, preset in PROVIDERS.items()
    ]


# -- settings --------------------------------------------------------------


def _clean_url(value: str) -> str:
    url = str(value or "").strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise TranslateError(
            "آدرس پایه باید با http:// یا https:// شروع شود (مثلاً "
            "https://api.openai.com/v1)."
        )
    return url


def settings_from_payload(
    payload: dict, base: TranslateSettings | None = None
) -> TranslateSettings:
    """Validate the provider form and return new settings."""
    current = base or TranslateSettings()
    provider = str(payload.get("provider") or current.provider or "openai")
    if provider not in PROVIDERS:
        raise TranslateError("provider نامعتبر است: %s" % provider)
    base_url = _clean_url(payload.get("base_url", current.base_url))
    model = str(payload.get("model", current.model) or "").strip()
    if not model:
        raise TranslateError("نام مدل را وارد کن (مثلاً gpt-4o-mini).")
    if len(model) > 120:
        raise TranslateError("نام مدل بیش از حد بلند است.")
    source = str(payload.get("source", current.source) or "auto")
    target = str(payload.get("target", current.target) or "fa")
    if source not in LANGUAGES:
        raise TranslateError("زبان مبدأ نامعتبر است.")
    if target not in LANGUAGES or target == "auto":
        raise TranslateError("زبان مقصد نامعتبر است.")
    voice = str(payload.get("voice", current.voice) or "").strip()
    if len(voice) > 120:
        raise TranslateError("نام صدا بیش از حد بلند است.")
    tts_engine = str(payload.get("tts_engine", current.tts_engine) or "sapi")
    if tts_engine not in TTS_ENGINES:
        raise TranslateError("موتور TTS نامعتبر است: %s" % tts_engine)
    try:
        tts_speed = float(payload.get("tts_speed", current.tts_speed) or 1.0)
    except (TypeError, ValueError) as exc:
        raise TranslateError("سرعت خواندن باید عدد باشد.") from exc
    tts_speed = min(2.0, max(0.5, tts_speed))
    try:
        timeout = float(payload.get("timeout", current.timeout) or 60)
    except (TypeError, ValueError) as exc:
        raise TranslateError("زمان انتظار باید عدد باشد.") from exc
    timeout = min(120.0, max(5.0, timeout))
    return TranslateSettings(
        provider=provider,
        base_url=base_url,
        model=model,
        source=source,
        target=target,
        voice=voice,
        tts_engine=tts_engine,
        tts_speed=tts_speed,
        timeout=timeout,
    )


class TranslateStore:
    """Owns ``translate.json`` and the Credential Manager key."""

    def __init__(
        self,
        config_file: str | Path | None = None,
        root: str | Path | None = None,
    ) -> None:
        self.config_file = (
            Path(config_file) if config_file is not None else None
        )
        base = (
            self.config_file.parent
            if self.config_file is not None
            else config_dir()
        )
        self.root = Path(root) if root is not None else base
        self.settings_file = self.root / "translate.json"
        self.settings = self._load()

    def _load(self) -> TranslateSettings:
        try:
            data = json.loads(self.settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return TranslateSettings()
        if not isinstance(data, dict):
            return TranslateSettings()
        try:
            return settings_from_payload(data, TranslateSettings())
        except TranslateError:
            # A hand-edited or half-written file must not break the shell.
            return TranslateSettings()

    def save(self) -> None:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.settings_file.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(self.settings.to_dict(), ensure_ascii=False, indent=2)
                + "\n",
                encoding="utf-8",
            )
            tmp.replace(self.settings_file)
        except OSError as exc:
            raise TranslateError("ذخیرهٔ تنظیمات ترجمه ناموفق بود: %s" % exc) from exc

    def apply(self, payload: dict) -> TranslateSettings:
        settings = settings_from_payload(payload, self.settings)
        self.settings = settings
        self.save()
        return settings

    # -- key --------------------------------------------------------------

    def has_key(self) -> bool:
        try:
            return bool(read_secret(KEY_NAME))
        except CredentialError:
            return False

    def read_key(self) -> str:
        try:
            return read_secret(KEY_NAME) or ""
        except CredentialError as exc:
            raise TranslateError(str(exc)) from exc

    def write_key(self, value: str) -> None:
        try:
            write_secret(KEY_NAME, value)
        except CredentialError as exc:
            raise TranslateError(str(exc)) from exc

    def clear_key(self) -> bool:
        try:
            return delete_secret(KEY_NAME)
        except CredentialError as exc:
            raise TranslateError(str(exc)) from exc

    def payload(self) -> dict:
        data = self.settings.to_dict()
        data["has_key"] = self.has_key()
        return data


# -- chunking --------------------------------------------------------------


def chunk_text(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split text on paragraphs, then sentences, so no request is huge."""
    text = (text or "").strip()
    if not text:
        return []
    chunks: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= limit:
            chunks.append(paragraph)
            continue
        buffer = ""
        for piece in re.split(r"(?<=[.!?؟])\s+", paragraph):
            while len(piece) > limit:
                if buffer:
                    chunks.append(buffer)
                    buffer = ""
                chunks.append(piece[:limit])
                piece = piece[limit:]
            if not buffer:
                buffer = piece
            elif len(buffer) + 1 + len(piece) <= limit:
                buffer += " " + piece
            else:
                chunks.append(buffer)
                buffer = piece
        if buffer:
            chunks.append(buffer)
    return chunks or [text]


# -- provider calls --------------------------------------------------------


def chat_endpoint(settings: TranslateSettings) -> str:
    base = settings.base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def models_endpoint(settings: TranslateSettings) -> str:
    base = settings.base_url.rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    return base + "/models"


def _error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read(2000)
    except Exception:  # noqa: BLE001 - the body is best effort
        return ""
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        return raw.decode("utf-8", "replace").strip()[:200]
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            return str(error.get("message") or "")[:200]
        if error:
            return str(error)[:200]
        return str(data.get("message") or "")[:200]
    return ""


def _http_message(exc: urllib.error.HTTPError, action: str) -> str:
    code = int(getattr(exc, "code", 0) or 0)
    detail = _error_detail(exc)
    if code in (401, 403):
        return "کلید API پذیرفته نشد (HTTP %d).%s" % (
            code,
            " " + detail if detail else "",
        )
    if code == 404:
        return (
            "آدرس یا مدل پیدا نشد (HTTP 404)؛ base_url و model را بررسی کن.%s"
            % (" " + detail if detail else "")
        )
    if code == 429:
        return "provider محدودیت نرخ داد (HTTP 429)؛ کمی بعد دوباره تلاش کن."
    if code >= 500:
        return "provider خطا داد (HTTP %d).%s" % (
            code,
            " " + detail if detail else "",
        )
    return "%s ناموفق بود (HTTP %d).%s" % (
        action,
        code,
        " " + detail if detail else "",
    )


def _request(
    url: str,
    *,
    payload: dict | None = None,
    api_key: str = "",
    timeout: float = 60.0,
    action: str,
) -> dict:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(4 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        raise TranslateError(_http_message(exc, action)) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        raise TranslateError(
            "اتصال به سرور ترجمه برقرار نشد: %s. آدرس پایه و اجرای سرور را "
            "بررسی کن." % reason
        ) from exc
    except TimeoutError as exc:
        raise TranslateError("پاسخی از سرور ترجمه نرسید (timeout).") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TranslateError("پاسخ provider قابل خواندن نبود (JSON نامعتبر).") from exc
    if not isinstance(parsed, dict):
        raise TranslateError("پاسخ provider ساختار مورد انتظار را ندارد.")
    return parsed


def _content_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


def _translate_chunk(
    chunk: str,
    settings: TranslateSettings,
    api_key: str,
) -> str:
    if settings.source == "auto":
        instruction = "Detect the language and translate the text into %s." % (
            LANGUAGE_NAMES[settings.target]
        )
    else:
        instruction = "Translate the text from %s into %s." % (
            LANGUAGE_NAMES[settings.source],
            LANGUAGE_NAMES[settings.target],
        )
    payload = {
        "model": settings.model,
        "temperature": 0.2,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a precise translator. %s Preserve line breaks, "
                    "numbers, names and formatting. Return only the translated "
                    "text, without quotes or explanations." % instruction
                ),
            },
            {"role": "user", "content": chunk},
        ],
    }
    data = _request(
        chat_endpoint(settings),
        payload=payload,
        api_key=api_key,
        timeout=settings.timeout,
        action="ترجمه",
    )
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise TranslateError("provider ترجمه‌ای برنگرداند (choices خالی است).")
    first = choices[0] if isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first.get("message"), dict) else {}
    text = _content_text(message.get("content")).strip()
    if not text and isinstance(first.get("text"), str):
        text = first["text"].strip()
    if not text:
        raise TranslateError("پاسخ provider متن خالی داشت.")
    return text


def complete_text(
    system: str,
    user: str,
    settings: TranslateSettings,
    api_key: str = "",
    action: str = "درخواست",
    temperature: float = 0.2,
    timeout: float | None = None,
) -> str:
    """Run one OpenAI-compatible chat completion and return its text."""
    payload = {
        "model": settings.model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    data = _request(
        chat_endpoint(settings),
        payload=payload,
        api_key=api_key,
        timeout=settings.timeout if timeout is None else timeout,
        action=action,
    )
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise TranslateError("provider پاسخی برنگرداند (choices خالی است).")
    first = choices[0] if isinstance(choices[0], dict) else {}
    message = first.get("message") if isinstance(first.get("message"), dict) else {}
    text = _content_text(message.get("content")).strip()
    if not text and isinstance(first.get("text"), str):
        text = first["text"].strip()
    if not text:
        raise TranslateError("پاسخ provider متن خالی داشت.")
    return text


def translate_text(
    text: str,
    settings: TranslateSettings,
    api_key: str = "",
) -> dict:
    """Translate ``text`` in chunks; return the text plus chunk count."""
    cleaned = (text or "").strip()
    if not cleaned:
        raise TranslateError("متنی برای ترجمه نیست.")
    if len(cleaned) > MAX_TEXT_CHARS:
        raise TranslateError(
            "متن بیش از %d نویسه است؛ آن را کوتاه‌تر کن."
            % MAX_TEXT_CHARS
        )
    if settings.provider == "openai" and not api_key:
        raise TranslateError(
            "کلید API ذخیره نشده؛ در تنظیمات ترجمه آن را وارد و ذخیره کن."
        )
    if settings.source != "auto" and settings.source == settings.target:
        return {
            "translation": cleaned,
            "chunks": 0,
            "provider": settings.provider,
            "model": settings.model,
        }

    chunks = chunk_text(cleaned)
    results = [_translate_chunk(chunk, settings, api_key) for chunk in chunks]
    return {
        "translation": "\n\n".join(results),
        "chunks": len(chunks),
        "provider": settings.provider,
        "model": settings.model,
    }


def probe_provider(settings: TranslateSettings, api_key: str = "") -> dict:
    """Check that the endpoint answers ``/models`` with the current key."""
    if settings.provider == "openai" and not api_key:
        raise TranslateError(
            "برای تست، اول کلید API را ذخیره کن."
        )
    data = _request(
        models_endpoint(settings),
        api_key=api_key,
        timeout=min(settings.timeout, 20.0),
        action="تست اتصال",
    )
    models = data.get("data")
    if not isinstance(models, list):
        models = data.get("models")
    count = len(models) if isinstance(models, list) else 0
    return {"ok": True, "models": count, "endpoint": models_endpoint(settings)}


# -- Windows SAPI speech ---------------------------------------------------


def _powershell() -> str:
    for name in ("powershell.exe", "powershell"):
        path = shutil.which(name)
        if path:
            return path
    raise TranslateError("Windows PowerShell پیدا نشد؛ پخش صدا در دسترس نیست.")


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def list_voices() -> list[str]:
    """Names of installed SAPI voices (may be an empty list)."""
    if os.name != "nt":
        return []
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "Add-Type -AssemblyName System.Speech;"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }"
    )
    try:
        result = subprocess.run(
            [
                _powershell(),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=25,
            creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def tts_to_wav(
    text: str, target: str | Path, voice: str = "", timeout: float = 180.0
) -> Path:
    """Render ``text`` to a WAV file with the Windows SAPI voice."""
    if os.name != "nt":
        raise TranslateError("تبدیل متن به گفتار فقط روی ویندوز در دسترس است.")
    cleaned = (text or "").strip()
    if not cleaned:
        raise TranslateError("متنی برای خواندن نیست.")
    if len(cleaned) > TTS_MAX_CHARS:
        raise TranslateError(
            "برای خواندن، متن را کوتاه‌تر کن (حداکثر %d نویسه)."
            % TTS_MAX_CHARS
        )
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, text_name = tempfile.mkstemp(
        prefix="typi3t-tts-", suffix=".txt", dir=str(path.parent)
    )
    os.close(handle)
    text_path = Path(text_name)
    try:
        text_path.write_text(cleaned, encoding="utf-8")
        script = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "$ErrorActionPreference='Stop';"
            "Add-Type -AssemblyName System.Speech;"
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            "$voice=%s; if($voice){ $s.SelectVoice($voice) };"
            "$s.SetOutputToWaveFile(%s);"
            "try { $s.Speak([IO.File]::ReadAllText(%s,[Text.Encoding]::UTF8)) } "
            "finally { $s.Dispose() }"
            % (
                _ps_quote(voice),
                _ps_quote(str(path)),
                _ps_quote(str(text_path)),
            )
        )
        result = subprocess.run(
            [
                _powershell(),
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW,
        )
        if result.returncode != 0 or not path.is_file() or path.stat().st_size <= 46:
            detail = (result.stderr or result.stdout or "").strip().splitlines()
            raise TranslateError(
                "خواندن با SAPI ناموفق بود: %s"
                % (" | ".join(detail[-2:]) or "خروجی صوتی ساخته نشد")
            )
    except subprocess.TimeoutExpired as exc:
        raise TranslateError("خواندن متن بیش از حد طول کشید.") from exc
    finally:
        try:
            text_path.unlink(missing_ok=True)
        except OSError:
            pass
    return path


def prune_tts(directory: Path, keep: int = 8) -> None:
    """Keep only the newest rendered WAV files."""
    try:
        files = sorted(
            (item for item in directory.glob("*.wav") if item.is_file()),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return
    for item in files[keep:]:
        try:
            item.unlink(missing_ok=True)
        except OSError:
            pass
