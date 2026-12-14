"""Global hotkeys on Windows: RegisterHotKey (toggle) and a low-level hook (push-to-talk)."""

from __future__ import annotations

import ctypes
import logging
import os
import re
import threading

try:  # pragma: no cover - wintypes is Windows only
    from ctypes import wintypes
except (ImportError, ValueError):  # pragma: no cover
    wintypes = None  # type: ignore[assignment]

LOG = logging.getLogger("typi3t.hotkey")

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C

VK_BACK = 0x08
VK_TAB = 0x09
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_PRIOR = 0x21
VK_NEXT = 0x22
VK_END = 0x23
VK_HOME = 0x24
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_INSERT = 0x2D
VK_DELETE = 0x2E

_NAMED_KEYS = {
    "space": VK_SPACE,
    "enter": VK_RETURN,
    "return": VK_RETURN,
    "tab": VK_TAB,
    "escape": VK_ESCAPE,
    "esc": VK_ESCAPE,
    "backspace": VK_BACK,
    "insert": VK_INSERT,
    "delete": VK_DELETE,
    "home": VK_HOME,
    "end": VK_END,
    "pageup": VK_PRIOR,
    "pagedown": VK_NEXT,
    "left": VK_LEFT,
    "right": VK_RIGHT,
    "up": VK_UP,
    "down": VK_DOWN,
}

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "windows": MOD_WIN,
    "super": MOD_WIN,
    "meta": MOD_WIN,
}


class HotkeyError(RuntimeError):
    """Raised when a hotkey cannot be parsed or registered."""


def _key_to_vk(name: str) -> int:
    key = name.strip().lower()
    if key in _NAMED_KEYS:
        return _NAMED_KEYS[key]

    if len(key) == 1:
        if "a" <= key <= "z" or "0" <= key <= "9":
            return ord(key.upper())

    match = re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", key)
    if match:
        return 0x6F + int(match.group(1))  # VK_F1 == 0x70

    raise HotkeyError("unknown key: %r" % name)


def _is_function_key(vk: int) -> bool:
    return 0x70 <= vk <= 0x87  # VK_F1 .. VK_F24


def parse_hotkey(spec: str, allow_bare: bool = False) -> tuple[int, int]:
    """Parse ``ctrl+alt+space`` into ``(modifiers, virtual_key)``.

    A bare key is rejected unless it is a function key (F1-F24), which works on
    its own as a dictation hotkey. ``allow_bare`` relaxes that for internal
    listeners such as the Escape-to-cancel tap.
    """
    parts = [part for part in re.split(r"\s*\+\s*", spec.strip()) if part]
    if not parts:
        raise HotkeyError("hotkey is empty")

    modifiers = 0
    key: int | None = None

    for part in parts:
        low = part.lower()
        if low in _MODIFIERS:
            modifiers |= _MODIFIERS[low]
            continue
        if key is not None:
            raise HotkeyError("hotkey has more than one key: %r" % spec)
        key = _key_to_vk(part)

    if key is None:
        raise HotkeyError("hotkey must contain a key: %r" % spec)
    if modifiers == 0 and not allow_bare and not _is_function_key(key):
        raise HotkeyError("hotkey must contain at least one modifier: %r" % spec)

    return modifiers, key


class HotkeyListener:
    """Background thread that turns a global hotkey into toggle callbacks."""

    def __init__(
        self,
        spec: str,
        callback,
        hotkey_id: int = 0x5459,
        allow_bare: bool = False,
    ):
        self.spec = spec
        self.modifiers, self.virtual_key = parse_hotkey(spec, allow_bare=allow_bare)
        self._callback = callback
        self._hotkey_id = hotkey_id
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._start_error: BaseException | None = None

    def start(self, timeout: float = 2.0) -> "HotkeyListener":
        if os.name != "nt":
            raise HotkeyError("global hotkeys are only implemented on Windows")

        if self._thread is not None and self._thread.is_alive():
            raise HotkeyError("hotkey listener is already running")

        self._ready.clear()
        self._start_error = None
        self._thread = threading.Thread(
            target=self._run,
            name="typi3t-hotkey",
            daemon=True,
        )
        self._thread.start()

        if not self._ready.wait(timeout):
            raise HotkeyError("hotkey listener did not start in time")
        if self._start_error is not None:
            raise HotkeyError(str(self._start_error)) from self._start_error
        return self

    def _run(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = int(kernel32.GetCurrentThreadId())

        registered = user32.RegisterHotKey(
            None,
            self._hotkey_id,
            self.modifiers | MOD_NOREPEAT,
            self.virtual_key,
        )
        if not registered:
            self._start_error = OSError(
                "RegisterHotKey failed; the hotkey is probably already in use (error %d)"
                % ctypes.get_last_error()
            )
            self._ready.set()
            return

        self._ready.set()
        message = wintypes.MSG()

        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == WM_HOTKEY and int(message.wParam) == self._hotkey_id:
                    try:
                        self._callback()
                    except Exception:  # noqa: BLE001 - keep the hotkey loop alive
                        LOG.exception("hotkey callback failed")
        finally:
            user32.UnregisterHotKey(None, self._hotkey_id)
            self._thread_id = None

    def stop(self, timeout: float = 2.0) -> None:
        thread_id = self._thread_id
        if thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None


if wintypes is not None:  # pragma: no cover - Windows only

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]


class KeyboardHookListener:
    """Push-to-talk via a low-level keyboard hook.

    ``on_press`` fires when the configured key goes down with the required
    modifiers held; ``on_release`` fires when that key is released. The key
    itself is swallowed so it does not type into the focused control.
    """

    def __init__(
        self,
        spec: str,
        on_press,
        on_release=None,
        suppress: bool = True,
        allow_bare: bool = False,
    ) -> None:
        self.spec = spec
        self.modifiers, self.virtual_key = parse_hotkey(spec, allow_bare=allow_bare)
        self._on_press = on_press
        self._on_release = on_release or (lambda: None)
        self._suppress = suppress
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._start_error: BaseException | None = None
        self._user32 = None
        self._hook_proc = None
        self._hook_handle = None
        self._pressed = False

    def start(self, timeout: float = 3.0) -> "KeyboardHookListener":
        if os.name != "nt":
            raise HotkeyError("keyboard hooks are only implemented on Windows")
        if self._thread is not None and self._thread.is_alive():
            raise HotkeyError("keyboard hook is already running")

        self._ready.clear()
        self._start_error = None
        self._thread = threading.Thread(
            target=self._run,
            name="typi3t-keyhook",
            daemon=True,
        )
        self._thread.start()

        if not self._ready.wait(timeout):
            raise HotkeyError("keyboard hook did not start in time")
        if self._start_error is not None:
            raise HotkeyError(str(self._start_error)) from self._start_error
        return self

    def _run(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.CallNextHookEx.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.CallNextHookEx.restype = ctypes.c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        user32.GetAsyncKeyState.restype = ctypes.c_short

        self._user32 = user32
        self._thread_id = int(kernel32.GetCurrentThreadId())

        proc_type = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            ctypes.c_int,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )
        self._hook_proc = proc_type(self._hook)
        self._hook_handle = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._hook_proc, None, 0
        )
        if not self._hook_handle:
            self._start_error = OSError(
                "SetWindowsHookEx failed (error %d)" % ctypes.get_last_error()
            )
            self._ready.set()
            return

        self._ready.set()
        message = wintypes.MSG()

        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(message))
                user32.DispatchMessageW(ctypes.byref(message))
        finally:
            if self._hook_handle:
                user32.UnhookWindowsHookEx(self._hook_handle)
                self._hook_handle = None
            self._thread_id = None

    def _hook(self, n_code, w_param, l_param) -> int:
        try:
            if n_code == 0 and w_param in (
                WM_KEYDOWN,
                WM_SYSKEYDOWN,
                WM_KEYUP,
                WM_SYSKEYUP,
            ):
                info = ctypes.cast(
                    l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)
                ).contents
                is_down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                if self._handle_key(int(info.vkCode), is_down):
                    return 1
        except Exception:  # noqa: BLE001 - never break the hook chain
            LOG.exception("keyboard hook failed")
        return self._user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _handle_key(self, vk_code: int, is_down: bool) -> bool:
        if vk_code != self.virtual_key:
            return False

        if is_down:
            if self._pressed:
                return self._suppress
            if not self._modifiers_down():
                return False
            self._pressed = True
            try:
                self._on_press()
            except Exception:  # noqa: BLE001 - keep the hook alive
                LOG.exception("push-to-talk press callback failed")
            return self._suppress

        if not self._pressed:
            return False
        self._pressed = False
        try:
            self._on_release()
        except Exception:  # noqa: BLE001 - keep the hook alive
            LOG.exception("push-to-talk release callback failed")
        return self._suppress

    def _modifiers_down(self) -> bool:
        user32 = self._user32

        def down(vk: int) -> bool:
            return bool(user32.GetAsyncKeyState(vk) & 0x8000)

        if self.modifiers & MOD_CONTROL and not down(VK_CONTROL):
            return False
        if self.modifiers & MOD_ALT and not down(VK_MENU):
            return False
        if self.modifiers & MOD_SHIFT and not down(VK_SHIFT):
            return False
        if self.modifiers & MOD_WIN and not (down(VK_LWIN) or down(VK_RWIN)):
            return False
        return True

    def stop(self, timeout: float = 2.0) -> None:
        thread_id = self._thread_id
        if thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
