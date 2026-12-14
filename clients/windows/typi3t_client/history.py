"""Recent dictation transcripts shared by the daemon and the web shell.

The dictation process appends every successful transcript; the shell reads the
same JSON file so the home page can show what was typed while another window
had focus. Entries are capped and old ones fall off automatically.

Set ``TYPI3T_HISTORY`` to override the file (used by tests).
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

from .config import config_dir

HISTORY_FILE_NAME = "dictation-history.json"
MAX_ENTRIES = 50
MAX_TEXT_CHARS = 4000
_LOCK = threading.Lock()


def history_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    override = os.environ.get("TYPI3T_HISTORY")
    if override:
        return Path(override)
    return config_dir() / HISTORY_FILE_NAME


def _read(path: Path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    clean = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        text = entry.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        clean.append(
            {
                "id": str(entry.get("id") or uuid.uuid4().hex),
                "text": text,
                "status": str(entry.get("status") or "done"),
                "ts": float(entry.get("ts") or 0.0),
            }
        )
    return clean


def _write(path: Path, entries: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    payload = {"version": 1, "entries": entries}
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def append_entry(
    text: str,
    status: str = "done",
    path: str | Path | None = None,
    max_entries: int = MAX_ENTRIES,
) -> dict | None:
    """Store one transcript and return it (``None`` for empty input)."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_TEXT_CHARS:
        cleaned = cleaned[:MAX_TEXT_CHARS]
    entry = {
        "id": uuid.uuid4().hex,
        "text": cleaned,
        "status": status or "done",
        "ts": time.time(),
    }
    target = history_path(path)
    with _LOCK:
        entries = _read(target)
        entries.insert(0, entry)
        del entries[max(1, int(max_entries)) :]
        try:
            _write(target, entries)
        except OSError:
            return None
    return entry


def load_entries(
    path: str | Path | None = None,
    limit: int = MAX_ENTRIES,
) -> list[dict]:
    entries = _read(history_path(path))
    if limit > 0:
        return entries[:limit]
    return entries


def delete_entry(
    entry_id: str, path: str | Path | None = None
) -> bool:
    target = history_path(path)
    wanted = str(entry_id or "")
    if not wanted:
        return False
    with _LOCK:
        entries = _read(target)
        kept = [entry for entry in entries if entry["id"] != wanted]
        if len(kept) == len(entries):
            return False
        try:
            _write(target, kept)
        except OSError:
            return False
    return True


def clear_entries(path: str | Path | None = None) -> int:
    target = history_path(path)
    with _LOCK:
        removed = len(_read(target))
        try:
            _write(target, [])
        except OSError:
            return 0
    return removed
