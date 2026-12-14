"""Threaded command queue so hotkey and tray threads never block."""

from __future__ import annotations

import logging
import queue
import threading

LOG = logging.getLogger("typi3t.controller")


class DictationController:
    """Run :class:`DictationApp` start/stop on a worker thread, one at a time."""

    def __init__(self, app, on_result=None, log=print) -> None:
        self._app = app
        self._on_result = on_result
        self._log = log
        self._queue: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._pending = 0
        self._busy = False
        self._stopped = False
        self._recording = False
        self._idle = threading.Event()
        self._idle.set()
        self._thread = threading.Thread(target=self._loop, name="typi3t-worker", daemon=True)

    def start(self) -> "DictationController":
        self._thread.start()
        return self

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._busy or self._pending > 0

    @property
    def recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def level(self) -> float:
        return self._app.level

    def request_toggle(self) -> bool:
        """Toggle recording; ignored while busy, pending or processing."""
        with self._lock:
            if self._stopped or self._busy or self._pending:
                return False
            command = "stop" if self._recording else "start"
            self._pending += 1
            self._idle.clear()
        self._queue.put(command)
        return True

    def request_start(self) -> bool:
        with self._lock:
            if self._stopped or self._busy or self._recording or self._pending:
                return False
            self._pending += 1
            self._idle.clear()
        self._queue.put("start")
        return True

    def request_stop(self) -> bool:
        """Stop recording. Also queues a stop behind a pending start."""
        with self._lock:
            if self._stopped or self._busy:
                return False
            if not self._recording and self._pending == 0:
                return False
            self._pending += 1
            self._idle.clear()
        self._queue.put("stop")
        return True

    def request_cancel(self) -> bool:
        """Drop the current recording without transcribing or typing anything.

        Only meaningful while recording; Esc while the model is already
        running would race with injection, so later presses are ignored.
        """
        with self._lock:
            if self._stopped or self._busy or not self._recording:
                return False
            self._pending += 1
            self._idle.clear()
        self._queue.put("cancel")
        return True

    def wait_idle(self, timeout: float = 10.0) -> bool:
        return self._idle.wait(timeout)

    def _loop(self) -> None:
        while True:
            command = self._queue.get()
            if command is None:
                break

            with self._lock:
                self._busy = True
                self._pending = max(0, self._pending - 1)

            try:
                if command == "start":
                    status = self._app.start()
                elif command == "stop":
                    status = self._app.stop()
                elif command == "cancel":
                    self._app.cancel()
                    status = "idle"
                else:
                    status = self._app.toggle()

                with self._lock:
                    self._recording = bool(self._app.recording)

                if status not in ("recording", "idle") and self._on_result is not None:
                    self._on_result(status, self._app.last_text)
            except Exception as exc:  # noqa: BLE001 - keep the worker alive
                LOG.exception("dictation command failed")
                self._log("[error] %s" % exc)
            finally:
                with self._lock:
                    self._busy = False
                    if self._pending == 0:
                        self._idle.set()

    def shutdown(self, timeout: float = 3.0) -> None:
        with self._lock:
            self._stopped = True
        try:
            self._app.cancel()
        except Exception:  # noqa: BLE001 - shutdown must not raise
            pass
        self._queue.put(None)
        if self._thread.is_alive():
            self._thread.join(timeout=timeout)
