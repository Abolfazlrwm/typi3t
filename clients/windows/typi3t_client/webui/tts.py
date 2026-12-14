"""Optional neural TTS engines for the web shell.

Three engines are supported:

* ``sapi``  - the built-in Windows voice (always available, no download).
* ``piper`` - rhasspy/piper as a separate process (MIT). Needs the Piper
  executable plus one ``.onnx`` voice; Persian voices come from
  ``rhasspy/piper-voices`` on Hugging Face.
* ``ava``   - tiny-ava v2, a 4-voice Persian/English ONNX model. Runs in
  process with ``onnxruntime`` (see :mod:`.ava_tts`).

Models live under ``%APPDATA%/typi3t/tts`` by default (override with
``TYPI3T_TTS_DIR``). Nothing is downloaded until the user asks for it, so the
offline default stays a single Windows SAPI voice.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import threading
import urllib.request
import zipfile
from pathlib import Path

from ..config import config_dir

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TTS_MAX_CHARS = 20_000

PIPER_RELEASE = (
    "https://github.com/rhasspy/piper/releases/download/"
    "2023.11.14-2/piper_windows_amd64.zip"
)
PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
PIPER_CATALOG = {
    "fa_IR-gyro-medium": "fa/fa_IR/gyro/medium/fa_IR-gyro-medium",
    "fa_IR-ganji-medium": "fa/fa_IR/ganji/medium/fa_IR-ganji-medium",
    "fa_IR-ganji_adabi-medium": "fa/fa_IR/ganji_adabi/medium/fa_IR-ganji_adabi-medium",
    "fa_IR-amir-medium": "fa/fa_IR/amir/medium/fa_IR-amir-medium",
    "fa_IR-magnoliasis-medium": "fa/fa_IR/magnoliasis/medium/fa_IR-magnoliasis-medium",
    "fa_IR-reza_ibrahim-medium": "fa/fa_IR/reza_ibrahim/medium/fa_IR-reza_ibrahim-medium",
}
PIPER_LABELS = {
    "fa_IR-gyro-medium": "گایرو (فارسی)",
    "fa_IR-ganji-medium": "گنجی (فارسی)",
    "fa_IR-ganji_adabi-medium": "گنجی ادبی (فارسی)",
    "fa_IR-amir-medium": "امیر (فارسی)",
    "fa_IR-magnoliasis-medium": "ماگنولیا (فارسی)",
    "fa_IR-reza_ibrahim-medium": "رضا ابراهیم (فارسی)",
}
# Some published Persian voices (for example ``fa_IR-amir-medium``) use
# multi-codepoint diphthongs that the MIT Piper binary cannot index; keep a
# list of voices that are known to work with the bundled executable.
PIPER_SAFE_VOICES = (
    "fa_IR-gyro-medium",
    "fa_IR-ganji-medium",
    "fa_IR-ganji_adabi-medium",
    "fa_IR-magnoliasis-medium",
    "fa_IR-reza_ibrahim-medium",
)
AVA_BASE = "https://raw.githubusercontent.com/mallahyari/tiny-ava/main/demo/assets"
AVA_FILES = {
    "tiny-ava-v2.onnx": AVA_BASE + "/tiny-ava-v2.onnx",
    "tiny-ava-v2.json": AVA_BASE + "/tiny-ava-v2.json",
    "lexicon_en.tsv": AVA_BASE + "/lexicon_en.tsv",
    "g2p/g2p_encoder.onnx": AVA_BASE + "/g2p/g2p_encoder.onnx",
    "g2p/g2p_decoder.onnx": AVA_BASE + "/g2p/g2p_decoder.onnx",
}

_INSTALL_LOCK = threading.Lock()


class TTSError(RuntimeError):
    """A user-facing TTS engine, install or synthesis problem."""


def tts_root() -> Path:
    override = os.environ.get("TYPI3T_TTS_DIR")
    return Path(override) if override else config_dir() / "tts"


def _piper_dir() -> Path:
    return tts_root() / "piper"


def _ava_dir() -> Path:
    return tts_root() / "tiny-ava"


def piper_executable() -> Path | None:
    candidates = []
    override = os.environ.get("TYPI3T_PIPER")
    if override:
        candidates.append(Path(override))
    base = _piper_dir()
    candidates.extend(
        [
            base / "piper.exe",
            base / "piper" / "piper.exe",
            base / "piper_windows_amd64" / "piper.exe",
        ]
    )
    found = shutil.which("piper")
    if found:
        candidates.append(Path(found))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def piper_voices() -> list[dict]:
    directory = _piper_dir() / "voices"
    if not directory.is_dir():
        return []
    voices = []
    for model in sorted(directory.glob("*.onnx")):
        config = model.with_suffix(".onnx.json")
        if not config.is_file():
            continue
        # The MIT Piper binary indexes one codepoint per phoneme. Voices that
        # publish multi-codepoint diphthongs (``fa_IR-amir-medium``) would fail
        # halfway through synthesis, so hide them instead of offering a broken
        # option.
        try:
            data = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        mapping = data.get("phoneme_id_map") if isinstance(data, dict) else None
        if not isinstance(mapping, dict):
            continue
        if any(len(str(key)) > 1 for key in mapping):
            continue
        code = model.stem.replace(".onnx", "")
        voices.append(
            {
                "code": code,
                "label": PIPER_LABELS.get(code, code),
            }
        )
    return voices


def _onnxruntime_available() -> bool:
    return importlib.util.find_spec("onnxruntime") is not None


def _ava_missing() -> list[str]:
    from . import ava_tts

    return ava_tts.missing_files(_ava_dir())


def engine_status() -> list[dict]:
    """Describe each engine for the settings page."""
    from .translate import list_voices

    sapi_voices = list_voices()
    engines = [
        {
            "code": "sapi",
            "label": "صدای ویندوز (SAPI)",
            "available": os.name == "nt",
            "installed": os.name == "nt",
            "missing": [] if os.name == "nt" else ["Windows only"],
            "hint": "بدون دانلود؛ کیفیت رباتیک اما همیشه در دسترس.",
            "voices": [{"code": name, "label": name} for name in sapi_voices],
            "catalog": [],
        }
    ]

    exe = piper_executable()
    voices = piper_voices()
    piper_missing = []
    if exe is None:
        piper_missing.append("piper.exe")
    if not voices:
        piper_missing.append("voices/*.onnx")
    engines.append(
        {
            "code": "piper",
            "label": "Piper (عصبی، آفلاین)",
            "available": exe is not None and bool(voices),
            "installed": exe is not None and bool(voices),
            "missing": piper_missing,
            "hint": "صداهای فارسی Piper؛ نصب خودکار از Hugging Face.",
            "voices": voices,
            "catalog": [
                {"code": code, "label": PIPER_LABELS.get(code, code)}
                for code in PIPER_SAFE_VOICES
            ],
        }
    )

    from .ava_tts import voice_labels

    ava_missing = _ava_missing()
    if not _onnxruntime_available():
        ava_missing = ava_missing + ["onnxruntime"]
    engines.append(
        {
            "code": "ava",
            "label": "tiny-ava (فارسی/انگلیسی)",
            "available": not ava_missing,
            "installed": not ava_missing,
            "missing": ava_missing,
            "hint": "چهار صدا، فارسی و انگلیسی؛ مدل ۴۶ مگابایتی.",
            "voices": voice_labels(),
            "catalog": [],
        }
    )
    return engines


def _engine_available(engine: str) -> dict | None:
    for item in engine_status():
        if item["code"] == engine:
            return item
    return None


# -- downloading -----------------------------------------------------------


def _download(url: str, target: Path, timeout: float = 300.0) -> Path:
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and target.stat().st_size > 0:
        return target
    temporary = target.with_suffix(target.suffix + ".part")
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "typi3t-tts/1.0",
            "Accept": "*/*",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            with open(temporary, "wb") as handle:
                while True:
                    chunk = response.read(1 << 20)
                    if not chunk:
                        break
                    handle.write(chunk)
    except Exception as exc:  # noqa: BLE001 - one short Persian message
        temporary.unlink(missing_ok=True)
        raise TTSError("دانلود مدل ناموفق بود (%s): %s" % (target.name, exc)) from exc
    if not temporary.is_file() or temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise TTSError("دانلود %s خالی برگشت؛ اتصال را بررسی کن." % target.name)
    temporary.replace(target)
    return target


def install_piper(voice: str = "fa_IR-gyro-medium") -> dict:
    """Fetch the Piper binary and one Persian voice."""
    code = str(voice or "fa_IR-gyro-medium")
    if code not in PIPER_CATALOG:
        raise TTSError("صدای Piper انتخاب‌شده شناخته نشد: %s" % code)
    if code not in PIPER_SAFE_VOICES:
        raise TTSError(
            "این صدا با Piper MIT سازگار نیست (دایفتانگ چندنویسه‌ای)؛ "
            "یکی از صداهای فهرست را انتخاب کن."
        )
    base = _piper_dir()
    exe = piper_executable()
    if exe is None:
        archive = base / "piper_windows_amd64.zip"
        _download(PIPER_RELEASE, archive)
        try:
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(base)
        except (OSError, zipfile.BadZipFile) as exc:
            raise TTSError("باز کردن بستهٔ Piper ناموفق بود: %s" % exc) from exc
        finally:
            archive.unlink(missing_ok=True)
        exe = piper_executable()
        if exe is None:
            raise TTSError("پس از استخراج، piper.exe پیدا نشد.")
    remote = PIPER_BASE + "/" + PIPER_CATALOG[code]
    _download(remote + ".onnx", base / "voices" / (code + ".onnx"))
    _download(remote + ".onnx.json", base / "voices" / (code + ".onnx.json"))
    return {"ok": True, "engine": "piper", "voice": code, "path": str(base)}


def install_ava() -> dict:
    """Fetch the tiny-ava v2 graph, G2P pair and English lexicon."""
    base = _ava_dir()
    for name, url in AVA_FILES.items():
        _download(url, base / name)
    from .ava_tts import missing_files

    missing = missing_files(base)
    if missing:
        raise TTSError("فایل‌های tiny-ava کامل نشدند: %s" % "، ".join(missing))
    return {"ok": True, "engine": "ava", "path": str(base)}


def install_engine(engine: str, voice: str = "") -> dict:
    engine = str(engine or "").strip()
    if engine not in ("piper", "ava"):
        raise TTSError("این موتور چیزی برای نصب ندارد: %s" % (engine or "?"))
    with _INSTALL_LOCK:
        if engine == "piper":
            return install_piper(voice or "fa_IR-gyro-medium")
        if not _onnxruntime_available():
            raise TTSError(
                "برای tiny-ava اول onnxruntime را نصب کن "
                "(pip install onnxruntime)؛ در نسخهٔ بسته‌بندی‌شده همراه است."
            )
        return install_ava()


# -- synthesis -------------------------------------------------------------


def _piper_synthesize(
    text: str,
    target: Path,
    voice: str,
    speed: float,
    timeout: float,
) -> Path:
    exe = piper_executable()
    if exe is None:
        raise TTSError("Piper نصب نشده؛ از تنظیمات ترجمه دکمهٔ نصب را بزن.")
    voices = piper_voices()
    if not voices:
        raise TTSError("صدای Piper نصب نشده؛ یک صدای فارسی نصب کن.")
    code = voice or voices[0]["code"]
    model = _piper_dir() / "voices" / (code + ".onnx")
    if not model.is_file():
        raise TTSError("صدای Piper «%s» نصب نشده." % code)
    length_scale = 1.0 / max(0.5, min(2.0, float(speed)))
    command = [
        str(exe),
        "--model",
        str(model),
        "--output_file",
        str(Path(target)),
        "--length_scale",
        "%.3f" % length_scale,
    ]
    try:
        result = subprocess.run(
            command,
            input=text.encode("utf-8"),
            cwd=str(exe.parent),
            capture_output=True,
            timeout=timeout,
            creationflags=NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise TTSError("ساخت صدا با Piper بیش از حد طول کشید.") from exc
    except OSError as exc:
        raise TTSError("اجرای Piper ناموفق بود: %s" % exc) from exc
    path = Path(target)
    if result.returncode != 0 or not path.is_file() or path.stat().st_size <= 46:
        detail = (result.stderr or result.stdout or b"").decode(
            "utf-8", "replace"
        ).strip()
        raise TTSError(
            "Piper صدا نساخت: %s" % (detail.splitlines()[-1] if detail else "خطای نامشخص")
        )
    return path


def _ava_synthesize(
    text: str,
    target: Path,
    voice: str,
    speed: float,
    timeout: float,
) -> Path:
    from . import ava_tts

    if not _onnxruntime_available():
        raise TTSError(
            "موتور tiny-ava به onnxruntime نیاز دارد "
            "(pip install onnxruntime) یا نسخهٔ نصب‌شده را استفاده کن."
        )
    try:
        return ava_tts.synthesize(
            text,
            Path(target),
            _ava_dir(),
            voice=voice or "parisa",
            speed=max(0.5, min(2.0, float(speed))),
        )
    except ava_tts.AvaError as exc:
        raise TTSError(str(exc)) from exc


def _has_persian(text: str) -> bool:
    return any("\u0600" <= ch <= "\u06ff" for ch in text)


def synthesize(
    text: str,
    target: str | Path,
    engine: str = "sapi",
    voice: str = "",
    speed: float = 1.0,
    timeout: float = 180.0,
) -> Path:
    """Render ``text`` to ``target`` with the selected engine."""
    cleaned = (text or "").strip()
    if not cleaned:
        raise TTSError("متنی برای خواندن نیست.")
    if len(cleaned) > TTS_MAX_CHARS:
        raise TTSError(
            "برای خواندن، متن را کوتاه‌تر کن (حداکثر %d نویسه)." % TTS_MAX_CHARS
        )
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = str(engine or "sapi")
    if engine == "sapi":
        from .translate import TranslateError, tts_to_wav

        try:
            return tts_to_wav(cleaned, path, voice, timeout)
        except TranslateError as exc:
            if _has_persian(cleaned):
                raise TTSError(
                    "%s — صدای ویندوز نصب‌شده فارسی نمی‌خواند؛ از موتور "
                    "Piper یا tiny-ava استفاده کن." % exc
                ) from exc
            raise
    if engine == "piper":
        return _piper_synthesize(cleaned, path, voice, speed, timeout)
    if engine == "ava":
        return _ava_synthesize(cleaned, path, voice, speed, timeout)
    raise TTSError("موتور TTS ناشناخته است: %s" % engine)
