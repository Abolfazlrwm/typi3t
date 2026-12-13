"""Local web shell: modern settings, studio and translate pages.

The shell is a small HTTP server bound to ``127.0.0.1`` and opened with
``msedge --app`` (or the default browser). Every request needs the per-session
token, so nothing outside this process can read or change the settings.
"""

from __future__ import annotations

from .server import WebShell, run_webui

__all__ = ["WebShell", "run_webui"]
