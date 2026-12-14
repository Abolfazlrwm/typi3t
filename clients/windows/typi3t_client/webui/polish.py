"""Optional AI polish for dictation transcripts.

When ``polish`` is on, the daemon sends the raw transcript to the configured
OpenAI-compatible provider (the same one the translate page uses) and injects
the cleaned text instead. This is strictly opt-in: the default keeps every
transcript local. Failures never block dictation — the raw text is used.
"""

from __future__ import annotations

DEFAULT_INSTRUCTION = (
    "متن دیکته‌شده را فقط از نظر نگارشی اصلاح کن: نقطه‌گذاری، فاصله، نیم‌فاصله، "
    "غلط‌های املایی واضح و شکستن جمله‌های خیلی بلند. معنی، لحن و واژه‌ها را عوض "
    "نکن، چیزی اضافه یا خلاصه نکن. فقط متن اصلاح‌شده را برگردان، بدون توضیح."
)
MAX_POLISH_CHARS = 6000


class PolishError(RuntimeError):
    """A user-facing polish problem (not configured, provider error)."""


def polish_text(
    text: str,
    store=None,
    instruction: str = "",
    timeout: float = 30.0,
) -> str:
    """Return the polished transcript; raises :class:`PolishError` on failure."""
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > MAX_POLISH_CHARS:
        raise PolishError("متن برای اصلاح بیش از حد بلند است.")

    from .translate import TranslateError, TranslateStore, complete_text

    if store is None:
        store = TranslateStore()
    settings = store.settings
    if not settings.model:
        raise PolishError("مدل provider در صفحهٔ ترجمه تنظیم نشده است.")
    try:
        api_key = store.read_key()
    except TranslateError:
        api_key = ""

    system = (instruction or "").strip() or DEFAULT_INSTRUCTION
    try:
        result = complete_text(
            system,
            cleaned,
            settings,
            api_key=api_key,
            action="اصلاح متن",
            temperature=0.1,
            timeout=timeout,
        )
    except TranslateError as exc:
        raise PolishError(str(exc)) from exc
    result = result.strip()
    if not result:
        raise PolishError("provider متن اصلاح‌شده برنگرداند.")
    return result
