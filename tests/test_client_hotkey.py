import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "clients" / "windows"))

from typi3t_client.hotkey import (  # noqa: E402
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    VK_CONTROL,
    VK_MENU,
    HotkeyError,
    KeyboardHookListener,
    parse_hotkey,
)


class HotkeyParseTests(unittest.TestCase):
    def test_ctrl_alt_space(self):
        modifiers, key = parse_hotkey("ctrl+alt+space")
        self.assertEqual(modifiers, MOD_CONTROL | MOD_ALT)
        self.assertEqual(key, 0x20)

    def test_case_and_whitespace(self):
        modifiers, key = parse_hotkey("  Ctrl + Shift + F9 ")
        self.assertEqual(modifiers, MOD_CONTROL | MOD_SHIFT)
        self.assertEqual(key, 0x78)

    def test_win_letter(self):
        modifiers, key = parse_hotkey("win+d")
        self.assertEqual(modifiers, MOD_WIN)
        self.assertEqual(key, ord("D"))

    def test_digit(self):
        modifiers, key = parse_hotkey("ctrl+7")
        self.assertEqual(key, ord("7"))

    def test_named_keys(self):
        self.assertEqual(parse_hotkey("alt+enter")[1], 0x0D)
        self.assertEqual(parse_hotkey("ctrl+esc")[1], 0x1B)
        self.assertEqual(parse_hotkey("alt+pageup")[1], 0x21)

    def test_rejects_missing_modifier(self):
        with self.assertRaises(HotkeyError):
            parse_hotkey("space")

    def test_bare_function_key_is_allowed(self):
        modifiers, key = parse_hotkey("F9")
        self.assertEqual(modifiers, 0)
        self.assertEqual(key, 0x78)

    def test_bare_letter_is_still_rejected(self):
        with self.assertRaises(HotkeyError):
            parse_hotkey("k")

    def test_allow_bare_permits_escape(self):
        modifiers, key = parse_hotkey("esc", allow_bare=True)
        self.assertEqual(modifiers, 0)
        self.assertEqual(key, 0x1B)
        with self.assertRaises(HotkeyError):
            parse_hotkey("esc")

    def test_rejects_missing_key(self):
        with self.assertRaises(HotkeyError):
            parse_hotkey("ctrl+alt")

    def test_rejects_multiple_keys(self):
        with self.assertRaises(HotkeyError):
            parse_hotkey("ctrl+a+b")

    def test_rejects_unknown_key(self):
        with self.assertRaises(HotkeyError):
            parse_hotkey("ctrl+nope")

    def test_rejects_empty(self):
        with self.assertRaises(HotkeyError):
            parse_hotkey("   ")


class FakeUser32:
    """Minimal stand-in for the user32 calls used by the hook."""

    def __init__(self, held=(VK_CONTROL, VK_MENU)):
        self.held = set(held)

    def GetAsyncKeyState(self, vk):
        return 0x8000 if vk in self.held else 0

    def CallNextHookEx(self, _hook, _code, _wparam, _lparam):
        return 0


class PushToTalkTests(unittest.TestCase):
    def _listener(self, held=(VK_CONTROL, VK_MENU), suppress=True):
        events = []
        listener = KeyboardHookListener(
            "ctrl+alt+space",
            on_press=lambda: events.append("press"),
            on_release=lambda: events.append("release"),
            suppress=suppress,
        )
        listener._user32 = FakeUser32(held)
        return listener, events

    def test_press_and_release_fire_callbacks(self):
        listener, events = self._listener()

        self.assertTrue(listener._handle_key(0x20, True))
        self.assertTrue(listener._handle_key(0x20, False))
        self.assertEqual(events, ["press", "release"])

    def test_requires_modifiers(self):
        listener, events = self._listener(held=())

        self.assertFalse(listener._handle_key(0x20, True))
        self.assertEqual(events, [])

    def test_auto_repeat_does_not_duplicate_press(self):
        listener, events = self._listener()

        self.assertTrue(listener._handle_key(0x20, True))
        self.assertTrue(listener._handle_key(0x20, True))
        self.assertEqual(events, ["press"])

    def test_release_without_press_is_ignored(self):
        listener, events = self._listener()

        self.assertFalse(listener._handle_key(0x20, False))
        self.assertEqual(events, [])

    def test_other_keys_pass_through(self):
        listener, events = self._listener()

        self.assertFalse(listener._handle_key(0x41, True))
        self.assertEqual(events, [])

    def test_suppress_can_be_disabled(self):
        listener, events = self._listener(suppress=False)

        self.assertFalse(listener._handle_key(0x20, True))
        self.assertFalse(listener._handle_key(0x20, False))
        self.assertEqual(events, ["press", "release"])

    def test_bare_function_key_needs_no_modifiers(self):
        events = []
        listener = KeyboardHookListener(
            "F9",
            on_press=lambda: events.append("press"),
            on_release=lambda: events.append("release"),
        )
        listener._user32 = FakeUser32(held=())

        self.assertTrue(listener._handle_key(0x78, True))
        self.assertTrue(listener._handle_key(0x78, False))
        self.assertEqual(events, ["press", "release"])


if __name__ == "__main__":
    unittest.main()
