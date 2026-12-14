"""Local web shell: modern settings, studio and translate pages.

The shell is a small HTTP server bound to ``127.0.0.1`` and opened with
``msedge --app`` (or the default browser). Every request needs the per-session
token, so nothing outside this process can read or change the settings.

The server module is imported lazily: the dictation daemon reuses
:mod:`.translate` and :mod:`.secrets` without pulling in ``http.server`` (and
the whole shell) at startup.
"""

from __future__ import annotations

__all__ = ["WebShell", "run_webui"]


def __getattr__(name: str):
    if name in __all__:
        from . import server

        return getattr(server, name)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))
