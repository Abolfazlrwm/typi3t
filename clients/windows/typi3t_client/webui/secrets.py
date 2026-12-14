"""Windows Credential Manager access for provider API keys.

The key is stored under ``typi3t/<name>`` and never written to
``client.json``. On other platforms every call raises ``CredentialError`` so
the UI can show a clear message instead of silently losing the key.
"""

from __future__ import annotations

import ctypes
import os

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168
CRED_MAX_CREDENTIAL_BLOB_SIZE = 5 * 512
PREFIX = "typi3t/"


class CredentialError(RuntimeError):
    """Raised when the credential store cannot be read or written."""


def _target(name: str) -> str:
    name = str(name or "").strip()
    if not name:
        raise CredentialError("credential name is empty")
    return PREFIX + name


def _require_windows() -> None:
    if os.name != "nt":
        raise CredentialError(
            "Windows Credential Manager فقط روی ویندوز در دسترس است."
        )


def _api():
    from ctypes import wintypes

    class CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    return ctypes.WinDLL("advapi32", use_last_error=True), CREDENTIALW, wintypes


def _detail(code: int) -> str:
    try:
        return " (winerror %d)" % code
    except Exception:  # noqa: BLE001 - formatting only
        return ""


def write_secret(name: str, value: str) -> None:
    """Store (or replace) a secret as a generic credential."""
    _require_windows()
    data = (value or "").encode("utf-8")
    if not data:
        raise CredentialError("secret is empty")
    if len(data) > CRED_MAX_CREDENTIAL_BLOB_SIZE:
        raise CredentialError(
            "کلید طولانی‌تر از حد Windows Credential Manager است."
        )
    advapi32, CREDENTIALW, wintypes = _api()
    advapi32.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIALW), wintypes.DWORD]
    advapi32.CredWriteW.restype = wintypes.BOOL

    blob = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    credential = CREDENTIALW()
    credential.Type = CRED_TYPE_GENERIC
    credential.TargetName = _target(name)
    credential.Comment = "typi3t provider key"
    credential.CredentialBlobSize = len(data)
    credential.CredentialBlob = ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte))
    credential.Persist = CRED_PERSIST_LOCAL_MACHINE
    credential.UserName = "typi3t"
    if not advapi32.CredWriteW(ctypes.byref(credential), 0):
        raise CredentialError(
            "ذخیرهٔ کلید در Windows Credential Manager ناموفق بود%s."
            % _detail(ctypes.get_last_error())
        )


def read_secret(name: str) -> str | None:
    """Return the stored secret, or ``None`` when the target does not exist."""
    _require_windows()
    advapi32, CREDENTIALW, wintypes = _api()
    advapi32.CredReadW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(CREDENTIALW)),
    ]
    advapi32.CredReadW.restype = wintypes.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    advapi32.CredFree.restype = None

    pointer = ctypes.POINTER(CREDENTIALW)()
    if not advapi32.CredReadW(
        _target(name), CRED_TYPE_GENERIC, 0, ctypes.byref(pointer)
    ):
        code = ctypes.get_last_error()
        if code == ERROR_NOT_FOUND:
            return None
        raise CredentialError(
            "خواندن کلید از Windows Credential Manager ناموفق بود%s."
            % _detail(code)
        )
    try:
        credential = pointer.contents
        raw = ctypes.string_at(
            credential.CredentialBlob, credential.CredentialBlobSize
        )
        return raw.decode("utf-8", "replace")
    finally:
        advapi32.CredFree(pointer)


def delete_secret(name: str) -> bool:
    """Delete the secret; return ``False`` when there was nothing to delete."""
    _require_windows()
    advapi32, _, wintypes = _api()
    advapi32.CredDeleteW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    advapi32.CredDeleteW.restype = wintypes.BOOL
    if not advapi32.CredDeleteW(_target(name), CRED_TYPE_GENERIC, 0):
        code = ctypes.get_last_error()
        if code == ERROR_NOT_FOUND:
            return False
        raise CredentialError(
            "حذف کلید از Windows Credential Manager ناموفق بود%s."
            % _detail(code)
        )
    return True
