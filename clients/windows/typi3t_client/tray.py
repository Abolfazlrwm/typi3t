"""Optional system-tray icon (requires pystray and Pillow)."""

from __future__ import annotations

import logging
import threading

from .overlay import STATE_COLORS, state_label

LOG = logging.getLogger("typi3t.tray")


class TrayHandle:
    def __init__(self, icon, make_image) -> None:
        self._icon = icon
        self._make_image = make_image

    def set_state(self, state: str) -> None:
        try:
            self._icon.icon = self._make_image(STATE_COLORS.get(state, STATE_COLORS["idle"]))
            self._icon.title = "typi3t — %s" % state_label(state)
        except Exception:  # noqa: BLE001 - cosmetic only
            pass

    def stop(self) -> None:
        try:
            self._icon.stop()
        except Exception:  # noqa: BLE001
            pass


def _make_image(color: str):
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((2, 2, 61, 61), fill=(20, 22, 26, 255), outline=color, width=4)
    draw.rounded_rectangle((26, 15, 38, 39), radius=6, fill=color)
    draw.line((32, 39, 32, 48), fill=color, width=3)
    draw.line((23, 48, 41, 48), fill=color, width=3)
    return image


def start_tray(controller, on_quit, log=print, on_settings=None) -> TrayHandle | None:
    """Start a tray icon in a background thread; ``None`` when deps are missing."""
    try:
        import pystray
        from PIL import Image  # noqa: F401 - checked here for a clear failure
    except ImportError:
        log("[tray] pystray/Pillow are not installed; running without a tray icon")
        return None

    def toggle(_icon=None, _item=None) -> None:
        controller.request_toggle()

    def settings(_icon=None, _item=None) -> None:
        if on_settings is not None:
            on_settings()

    def quit_(_icon=None, _item=None) -> None:
        on_quit()

    items = [pystray.MenuItem("شروع/توقف دیکته", toggle, default=True)]
    if on_settings is not None:
        items.append(pystray.MenuItem("تنظیمات…", settings))
    items.append(pystray.MenuItem("خروج", quit_))

    icon = pystray.Icon(
        "typi3t",
        _make_image(STATE_COLORS["idle"]),
        "typi3t",
        menu=pystray.Menu(*items),
    )

    def runner() -> None:
        try:
            icon.run()
        except Exception as exc:  # noqa: BLE001 - tray is optional
            LOG.exception("tray failed")
            log("[tray] %s" % exc)

    threading.Thread(target=runner, name="typi3t-tray", daemon=True).start()
    return TrayHandle(icon, _make_image)
