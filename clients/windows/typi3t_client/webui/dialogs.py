"""Native Windows folder picker for the web settings form.

The browser cannot open a native directory dialog, so ``/api/browse`` calls
this helper. It blocks the request thread only while the dialog is open; the
server keeps answering other requests. Anything unexpected returns ``None``:
the text field always remains usable.
"""

from __future__ import annotations

import ctypes
import os


def pick_folder(initial: str = "", title: str = "انتخاب پوشه") -> str | None:
    """Show the shell folder picker and return the chosen path (or None)."""
    if os.name != "nt":
        return None
    try:
        return _browse(initial, title)
    except Exception:  # noqa: BLE001 - never break the settings page
        return None


def _browse(initial: str, title: str) -> str | None:
    from ctypes import wintypes

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", wintypes.HWND),
            ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", wintypes.LPWSTR),
            ("lpszTitle", wintypes.LPCWSTR),
            ("ulFlags", wintypes.UINT),
            ("lpfn", ctypes.c_void_p),
            ("lParam", wintypes.LPARAM),
            ("iImage", ctypes.c_int),
        ]

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)

    shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFOW)]
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
    shell32.SHParseDisplayName.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.ULONG,
        ctypes.POINTER(wintypes.ULONG),
    ]
    shell32.SHParseDisplayName.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    user32.GetForegroundWindow.restype = wintypes.HWND

    ole32.CoInitialize(None)
    pidl_root = ctypes.c_void_p()
    try:
        if initial and os.path.isdir(initial):
            shell32.SHParseDisplayName(
                initial, None, ctypes.byref(pidl_root), 0, None
            )

        shown = ctypes.create_unicode_buffer(260)
        info = BROWSEINFOW()
        info.hwndOwner = user32.GetForegroundWindow()
        info.pidlRoot = pidl_root
        info.pszDisplayName = ctypes.cast(shown, wintypes.LPWSTR)
        info.lpszTitle = title
        # dirs only | new resizable dialog | edit box for a typed path
        info.ulFlags = 0x00000001 | 0x00000040 | 0x00000010

        pidl = shell32.SHBrowseForFolderW(ctypes.byref(info))
        if not pidl:
            return None
        try:
            selected = ctypes.create_unicode_buffer(32768)
            if not shell32.SHGetPathFromIDListW(pidl, selected):
                return None
            return selected.value or None
        finally:
            ole32.CoTaskMemFree(pidl)
    finally:
        if pidl_root:
            ole32.CoTaskMemFree(pidl_root)
        ole32.CoUninitialize()
