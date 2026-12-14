"""Local HTTP shell for the modern settings, studio and translate pages.

Design notes
------------
* The server binds to ``127.0.0.1`` on an ephemeral port. The first page load
  carries a random token; the token is stored as an HttpOnly/SameSite cookie
  and every later request must present it. There is no CORS header, so another
  website cannot drive this API even if it guesses the port.
* Pages are plain HTML/CSS/JS in ``assets/``; no build step, no CDN.
* ``msedge --app`` gives a chromeless window. When Edge is missing we fall back
  to the default browser. A dedicated ``--user-data-dir`` keeps the shell out
  of the user's normal Edge session.
* Closing the window fires ``pagehide`` -> ``/api/close``; the process exits a
  few seconds later. A generous idle timeout covers browser crashes.
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from .. import __version__, launcher
from ..capture import (
    CaptureError,
    default_input_device,
    list_input_devices,
    probe_device,
)
from ..config import (
    ClientConfig,
    ConfigError,
    config_dir,
    config_path,
    load_config,
    save_config,
)
from ..history import clear_entries, delete_entry, load_entries
from ..settings import config_from_form, guessed_model_dir, guessed_tinyasr_dir
from ..systemaudio import probe_loopback
from .dialogs import pick_folder, save_file
from .studio import StudioError, StudioStore, export_content, probe_duration
from .translate import (
    TranslateError,
    TranslateStore,
    language_options,
    list_voices,
    probe_provider,
    provider_options,
    prune_tts,
    settings_from_payload,
    translate_text,
    tts_to_wav,
)
from . import tts as tts_engines

ASSETS = Path(__file__).resolve().parent / "assets"
CODE_ROOT = Path(__file__).resolve().parents[4]
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 1024 * 1024 * 1024
PAGES = ("home", "studio", "translate", "models", "settings")

mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("text/javascript", ".js")


class WebUIUnavailable(RuntimeError):
    """Raised when no browser could be opened for the shell."""


# -- payload helpers -------------------------------------------------------


def form_from_payload(payload: dict) -> dict:
    """Map the JSON sent by the browser onto the Tk form's string values.

    Keeping this tiny adapter means both UIs share ``config_from_form`` and
    therefore the exact same validation and ``client.json`` fields.
    """
    raw_device = payload.get("device")
    if raw_device in (None, ""):
        device = ""
    else:
        try:
            device = str(int(raw_device))
        except (TypeError, ValueError) as exc:
            raise ConfigError("device must be an integer index") from exc

    return {
        "backend": payload.get("backend") or "shenava",
        "model_dir": payload.get("model_dir") or "",
        "tinyasr_dir": payload.get("tinyasr_dir") or "",
        "tinyasr_beam": payload.get("tinyasr_beam"),
        "tinyasr_langs": payload.get("tinyasr_langs") or "fa",
        "hotkey": payload.get("hotkey") or "",
        "hotkey_mode": payload.get("hotkey_mode") or "push-to-talk",
        "cancel_on_escape": bool(payload.get("cancel_on_escape", True)),
        "save_history": bool(payload.get("save_history", True)),
        "polish": bool(payload.get("polish")),
        "polish_prompt": payload.get("polish_prompt") or "",
        "language": payload.get("language") or "fa",
        "device": device,
        "device_key": payload.get("device_key") or "",
        "prefer_wasapi": bool(payload.get("prefer_wasapi")),
        "capture_source": payload.get("capture_source") or "microphone",
        "profile": payload.get("profile") or "normal",
        "streaming": bool(payload.get("streaming")),
        "preview": bool(payload.get("preview")),
        "inject_method": payload.get("inject_method") or "sendinput",
        "overlay_style": payload.get("overlay_style") or "pill",
        "replacements": payload.get("replacements") or {},
    }


def _int_or(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float_or(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _dir_size(path: Path) -> int:
    total = 0
    try:
        for entry in path.rglob("*"):
            if entry.is_file():
                try:
                    total += entry.stat().st_size
                except OSError:
                    continue
    except OSError:
        return total
    return total


def _dir_info(path: Path | None, valid) -> dict:
    if path is None:
        return {"path": None, "exists": False, "ok": False, "bytes": 0}
    exists = path.is_dir()
    return {
        "path": str(path),
        "exists": exists,
        "ok": bool(valid(path)) if exists else False,
        "bytes": _dir_size(path) if exists else 0,
    }


def _diarization_ok(path: Path) -> bool:
    return all(
        (path / name).is_file() for name in ("segmentation.onnx", "embedding.onnx")
    )


def diarization_dir() -> Path:
    """Where diarization models live, mirroring voicecore's default."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "models" / "diarization"
    return CODE_ROOT / "models" / "diarization"


def browser_candidates() -> list[Path]:
    roots = [
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("ProgramFiles"),
        os.environ.get("LOCALAPPDATA"),
    ]
    found: list[Path] = []
    for root in roots:
        if not root:
            continue
        base = Path(root)
        found.append(base / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    for root in roots:
        if not root:
            continue
        base = Path(root)
        found.append(base / "Google" / "Chrome" / "Application" / "chrome.exe")
    unique: list[Path] = []
    for candidate in found:
        if candidate.is_file() and candidate not in unique:
            unique.append(candidate)
    return unique


def work_area() -> tuple[int, int, int, int] | None:
    """Return (left, top, width, height) of the usable desktop, if known."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        # SPI_GETWORKAREA: excludes the taskbar, so the save bar stays visible.
        if not ctypes.windll.user32.SystemParametersInfoW(
            0x0030, 0, ctypes.byref(rect), 0
        ):
            return None
        width = int(rect.right - rect.left)
        height = int(rect.bottom - rect.top)
        if width <= 0 or height <= 0:
            return None
        return int(rect.left), int(rect.top), width, height
    except Exception:  # noqa: BLE001 - geometry is a nicety, never a blocker
        return None


def window_flags() -> list[str]:
    """Size and centre the --app window inside the desktop work area."""
    work = work_area()
    if work is None:
        return ["--window-size=1180,820"]
    left, top, area_w, area_h = work
    width = max(760, min(1280, area_w - 80))
    height = max(560, min(860, area_h - 60))
    x = left + max(0, (area_w - width) // 2)
    y = top + max(0, (area_h - height) // 2)
    return [
        "--window-size=%d,%d" % (width, height),
        "--window-position=%d,%d" % (x, y),
    ]


# -- shell -----------------------------------------------------------------


class WebShell:
    """Owns the HTTP server, the token and the browser process."""

    def __init__(
        self,
        config_file: str | Path | None = None,
        *,
        idle_seconds: float = 1800.0,
        close_grace: float = 10.0,
    ) -> None:
        self.config_file = Path(config_file) if config_file is not None else config_path()
        self.token = secrets.token_urlsafe(24)
        self.idle_seconds = idle_seconds
        self.close_grace = close_grace
        self.stop_event = threading.Event()
        self.last_seen = time.monotonic()
        self.closing_at: float | None = None
        self.page_epoch = 0
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.browser: subprocess.Popen | None = None
        self.studio = StudioStore(self.config_file)
        self.translate = TranslateStore(self.config_file)
        self.tts_dir = self.translate.root / "tts"

    # -- lifecycle -------------------------------------------------------

    def start(self) -> "WebShell":
        handler = self._make_handler()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(
            target=self.httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="typi3t-webui",
            daemon=True,
        )
        self.thread.start()
        self.last_seen = time.monotonic()
        return self

    @property
    def port(self) -> int:
        if self.httpd is None:
            raise RuntimeError("the web shell has not been started")
        return int(self.httpd.server_address[1])

    def url(self, page: str = "home") -> str:
        query = "t=" + quote(self.token)
        if page and page != "home":
            query += "&page=" + quote(page)
        return "http://127.0.0.1:%d/?%s" % (self.port, query)

    def touch(self) -> None:
        self.last_seen = time.monotonic()
        self.closing_at = None

    def request_close(self, page: str | None = None) -> None:
        """Honor a window close, but ignore a beacon from a replaced document.

        Every index load bumps ``page_epoch``; the page keeps its epoch in a
        readable cookie. A reload sends the old epoch (or races the new load),
        so the server does not shut down under the freshly loaded page.
        """
        if page is not None and str(page) != str(self.page_epoch):
            return
        self.closing_at = time.monotonic() + self.close_grace

    def wait(self) -> None:
        """Block until the window closes, the API quits, or the idle limit."""
        while not self.stop_event.is_set():
            now = time.monotonic()
            if self.closing_at is not None and now >= self.closing_at:
                break
            if now - self.last_seen >= self.idle_seconds:
                break
            self.stop_event.wait(0.25)

    def stop(self) -> None:
        if self.stop_event.is_set():
            return
        self.stop_event.set()
        httpd = self.httpd
        if httpd is not None:
            try:
                httpd.shutdown()
            except Exception:  # noqa: BLE001 - shutdown must never raise
                pass
            try:
                httpd.server_close()
            except Exception:  # noqa: BLE001
                pass
        thread = self.thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=3.0)

    def open_window(self, url: str | None = None) -> bool:
        target = url or self.url()
        profile = config_dir() / "webprofile"
        try:
            profile.mkdir(parents=True, exist_ok=True)
        except OSError:
            profile = None
        for exe in browser_candidates():
            command = [
                str(exe),
                "--app=" + target,
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate,msEdgeTranslate",
            ] + window_flags()
            if profile is not None:
                command.append("--user-data-dir=" + str(profile))
            try:
                self.browser = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except OSError:
                self.browser = None
        try:
            return bool(webbrowser.open(target))
        except Exception:  # noqa: BLE001 - webbrowser is best effort
            return False

    def close_browser(self) -> None:
        process = self.browser
        self.browser = None
        if process is None or process.poll() is not None:
            return
        if os.name == "nt":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=10.0,
                    creationflags=flags,
                )
                return
            except (OSError, subprocess.SubprocessError):
                pass
        try:
            process.terminate()
        except OSError:
            pass

    # -- HTTP handler ----------------------------------------------------

    def _make_handler(self):
        shell = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "typi3t-web/0.1"
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):  # noqa: D401 - quiet by design
                return

            def do_GET(self):  # noqa: N802 - http.server API
                shell.handle_get(self)

            def do_POST(self):  # noqa: N802 - http.server API
                shell.handle_post(self)

            def do_HEAD(self):  # noqa: N802 - http.server API
                shell.handle_get(self, head=True)

        return Handler

    def token_ok(self, http: BaseHTTPRequestHandler) -> bool:
        header = http.headers.get("X-Token") or ""
        if header and secrets.compare_digest(header, self.token):
            return True
        cookie = http.headers.get("Cookie") or ""
        for part in cookie.split(";"):
            name, _, value = part.strip().partition("=")
            if name == "typi3t_token" and secrets.compare_digest(value, self.token):
                return True
        return False

    def handle_get(self, http: BaseHTTPRequestHandler, head: bool = False) -> None:
        parsed = urlparse(http.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            query = parse_qs(parsed.query)
            supplied = (query.get("t") or [""])[0]
            if not (
                (supplied and secrets.compare_digest(supplied, self.token))
                or self.token_ok(http)
            ):
                return self._send_forbidden(http, head)
            self.touch()
            return self._serve_index(http, head)
        if path.startswith("/assets/"):
            if not self.token_ok(http):
                return self._send_forbidden(http, head)
            self.touch()
            return self._serve_asset(http, path[len("/assets/"):], head)
        if path == "/favicon.ico":
            http.send_response(204)
            http.send_header("Content-Length", "0")
            http.end_headers()
            return
        if path.startswith("/api/"):
            if not self.token_ok(http):
                return self._send_json(http, 401, {"ok": False, "error": "unauthorized"})
            self.touch()
            if path == "/api/studio/audio":
                return self._serve_studio_audio(http)
            if path == "/api/translate/audio":
                return self._serve_tts_audio(http)
            return self._api_get(http, path)
        return self._send_json(http, 404, {"ok": False, "error": "not found"})

    def handle_post(self, http: BaseHTTPRequestHandler) -> None:
        path = urlparse(http.path).path
        if not path.startswith("/api/"):
            return self._send_json(http, 404, {"ok": False, "error": "not found"})
        if not self.token_ok(http):
            return self._send_json(http, 401, {"ok": False, "error": "unauthorized"})
        self.touch()
        if path == "/api/studio/upload":
            # The body is the raw file, streamed to disk; never JSON-parsed.
            return self._handle_upload(http)
        if path == "/api/close":
            # ``sendBeacon`` may send an empty or non-JSON body; tolerate both.
            return self._api_post(http, path, self._read_close(http))
        try:
            payload = self._read_json(http)
        except ValueError as exc:
            return self._send_json(http, 400, {"ok": False, "error": str(exc)})
        try:
            return self._api_post(http, path, payload)
        except StudioError as exc:
            return self._send_json(http, 400, {"ok": False, "error": str(exc)})
        except TranslateError as exc:
            return self._send_json(http, 400, {"ok": False, "error": str(exc)})
        except tts_engines.TTSError as exc:
            return self._send_json(http, 400, {"ok": False, "error": str(exc)})
        except ConfigError as exc:
            return self._send_json(http, 400, {"ok": False, "error": str(exc)})
        except CaptureError as exc:
            return self._send_json(http, 200, {"ok": False, "error": str(exc)})
        except Exception as exc:  # noqa: BLE001 - a bad request must not drop the socket
            print("[web] %s" % exc, file=sys.stderr, flush=True)
            return self._send_json(http, 500, {"ok": False, "error": str(exc)})

    def _handle_upload(self, http: BaseHTTPRequestHandler) -> None:
        query = parse_qs(urlparse(http.path).query)
        name = (query.get("name") or ["audio.wav"])[0]
        try:
            length = int(http.headers.get("Content-Length") or 0)
        except ValueError:
            return self._send_json(
                http, 400, {"ok": False, "error": "invalid Content-Length"}
            )
        if length <= 0:
            return self._send_json(http, 400, {"ok": False, "error": "empty upload"})
        if length > MAX_UPLOAD_BYTES:
            return self._send_json(
                http,
                413,
                {"ok": False, "error": "فایل بزرگ‌تر از حد مجاز (۱ گیگابایت) است."},
            )
        try:
            job = self.studio.new_job(name)
        except StudioError as exc:
            return self._send_json(http, 400, {"ok": False, "error": str(exc)})
        try:
            with open(job.path, "wb") as handle:
                remaining = length
                while remaining > 0:
                    chunk = http.rfile.read(min(1 << 20, remaining))
                    if not chunk:
                        raise StudioError("اتصال در میانهٔ آپلود قطع شد.")
                    handle.write(chunk)
                    remaining -= len(chunk)
            self.studio.finish_upload(job)
        except (OSError, StudioError) as exc:
            self.studio.discard(job)
            return self._send_json(http, 400, {"ok": False, "error": str(exc)})
        return self._send_json(
            http, 200, {"ok": True, "job": self.studio.payload(job)}
        )

    def _read_close(self, http: BaseHTTPRequestHandler) -> dict:
        """Parse the close beacon leniently: it may be empty or truncated."""
        try:
            length = int(http.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if length <= 0 or length > 4096:
            return {}
        try:
            data = json.loads(http.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _read_json(self, http: BaseHTTPRequestHandler) -> dict:
        try:
            length = int(http.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise ValueError("invalid Content-Length") from exc
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValueError("request body is too large")
        raw = http.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("body must be valid JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("body must be a JSON object")
        return data

    # -- responses -------------------------------------------------------

    def _send_json(self, http, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        http.send_response(status)
        http.send_header("Content-Type", "application/json; charset=utf-8")
        http.send_header("Content-Length", str(len(body)))
        http.send_header("Cache-Control", "no-store")
        http.send_header("X-Content-Type-Options", "nosniff")
        http.end_headers()
        if http.command != "HEAD":
            http.wfile.write(body)

    def _send_forbidden(self, http, head: bool = False) -> None:
        body = (
            "<!doctype html><html lang=\"fa\" dir=\"rtl\"><meta charset=\"utf-8\">"
            "<title>typi3t</title><body style=\"font-family:Tahoma;background:#0b0d12;"
            "color:#e9edf5;display:grid;place-items:center;height:100vh;margin:0\">"
            "<div style=\"text-align:center\"><h2>لینک نامعتبر است</h2>"
            "<p style=\"color:#9aa3b2\">این پنجره را از داخل typi3t باز کن.</p></div>"
            "</body></html>"
        ).encode("utf-8")
        http.send_response(403)
        http.send_header("Content-Type", "text/html; charset=utf-8")
        http.send_header("Content-Length", str(len(body)))
        http.send_header("Cache-Control", "no-store")
        http.end_headers()
        if not head:
            http.wfile.write(body)

    def _serve_index(self, http, head: bool = False) -> None:
        try:
            body = (ASSETS / "index.html").read_bytes()
        except OSError as exc:
            return self._send_json(http, 500, {"ok": False, "error": str(exc)})
        http.send_response(200)
        http.send_header("Content-Type", "text/html; charset=utf-8")
        http.send_header("Content-Length", str(len(body)))
        http.send_header("Cache-Control", "no-store")
        http.send_header("Referrer-Policy", "no-referrer")
        http.send_header("X-Frame-Options", "DENY")
        http.send_header("X-Content-Type-Options", "nosniff")
        http.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'none'",
        )
        http.send_header(
            "Set-Cookie",
            "typi3t_token=%s; Path=/; HttpOnly; SameSite=Strict" % self.token,
        )
        self.page_epoch += 1
        http.send_header(
            "Set-Cookie",
            "typi3t_page=%d; Path=/; SameSite=Strict" % self.page_epoch,
        )
        http.end_headers()
        if not head:
            http.wfile.write(body)

    def _serve_asset(self, http, relative: str, head: bool = False) -> None:
        root = ASSETS.resolve()
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return self._send_json(http, 404, {"ok": False, "error": "not found"})
        if not candidate.is_file():
            return self._send_json(http, 404, {"ok": False, "error": "not found"})
        try:
            body = candidate.read_bytes()
        except OSError as exc:
            return self._send_json(http, 500, {"ok": False, "error": str(exc)})
        content_type = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        http.send_response(200)
        http.send_header("Content-Type", content_type)
        http.send_header("Content-Length", str(len(body)))
        http.send_header("Cache-Control", "no-store")
        http.send_header("X-Content-Type-Options", "nosniff")
        http.end_headers()
        if not head:
            http.wfile.write(body)

    def _serve_studio_audio(self, http) -> None:
        """Serve an upload with byte ranges so the player can seek."""
        identifier = (parse_qs(urlparse(http.path).query).get("id") or [""])[0]
        job = self.studio.get(identifier)
        if job is None:
            return self._send_json(http, 404, {"ok": False, "error": "not found"})
        self._serve_media(http, job.path)

    def _serve_tts_audio(self, http) -> None:
        """Serve a rendered TTS file; the id is generated by this server."""
        identifier = (parse_qs(urlparse(http.path).query).get("id") or [""])[0]
        if not re.fullmatch(r"[0-9a-f]{12}\.wav", identifier or ""):
            return self._send_json(http, 404, {"ok": False, "error": "not found"})
        self._serve_media(http, self.tts_dir / identifier)

    def _serve_media(self, http, path: Path) -> None:
        path = Path(path)
        if not path.is_file():
            return self._send_json(http, 404, {"ok": False, "error": "not found"})
        try:
            size = path.stat().st_size
        except OSError as exc:
            return self._send_json(http, 500, {"ok": False, "error": str(exc)})

        start, end = 0, size - 1
        status = 200
        header = http.headers.get("Range") or ""
        if header.startswith("bytes="):
            spec = header[len("bytes="):].split(",")[0].strip()
            first, _, last = spec.partition("-")
            try:
                if first:
                    start = max(0, int(first))
                    end = int(last) if last else size - 1
                elif last:
                    start = max(0, size - int(last))
            except ValueError:
                start, end = 0, size - 1
            start = min(start, size - 1)
            end = min(max(start, end), size - 1)
            status = 206

        length = end - start + 1
        content_type = mimetypes.guess_type(str(path))[0] or "audio/wav"
        http.send_response(status)
        http.send_header("Content-Type", content_type)
        http.send_header("Content-Length", str(length))
        http.send_header("Accept-Ranges", "bytes")
        http.send_header("Cache-Control", "no-store")
        http.send_header("X-Content-Type-Options", "nosniff")
        if status == 206:
            http.send_header(
                "Content-Range", "bytes %d-%d/%d" % (start, end, size)
            )
        http.end_headers()
        if http.command == "HEAD":
            return
        try:
            with open(path, "rb") as handle:
                handle.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = handle.read(min(65536, remaining))
                    if not chunk:
                        break
                    http.wfile.write(chunk)
                    remaining -= len(chunk)
        except (OSError, BrokenPipeError):
            return

    # -- API (read) ------------------------------------------------------

    def _api_get(self, http, path: str) -> None:
        query = parse_qs(urlparse(http.path).query)
        try:
            if path == "/api/config":
                return self._send_json(http, 200, self._config_payload())
            if path == "/api/devices":
                return self._send_json(http, 200, self._devices_payload())
            if path == "/api/models":
                return self._send_json(http, 200, self._models_payload())
            if path == "/api/history":
                return self._send_json(
                    http, 200, {"ok": True, "entries": load_entries()}
                )
            if path == "/api/ping":
                return self._send_json(http, 200, {"ok": True})
            if path == "/api/studio/history":
                return self._send_json(
                    http, 200, {"ok": True, "jobs": self.studio.summaries()}
                )
            if path == "/api/studio/job":
                job = self.studio.get((query.get("id") or [""])[0])
                if job is None:
                    return self._send_json(
                        http, 404, {"ok": False, "error": "job not found"}
                    )
                return self._send_json(
                    http, 200, {"ok": True, "job": self.studio.payload(job)}
                )
            if path == "/api/translate/settings":
                return self._send_json(
                    http,
                    200,
                    {
                        "ok": True,
                        "settings": self.translate.payload(),
                        "languages": language_options(),
                        "providers": provider_options(),
                    },
                )
        except CaptureError as exc:
            return self._send_json(http, 200, {"ok": False, "error": str(exc)})
        return self._send_json(http, 404, {"ok": False, "error": "not found"})

    # -- API (write) -----------------------------------------------------

    def _api_post(self, http, path: str, payload: dict) -> None:
        if path == "/api/config":
            return self._send_json(http, 200, self._save(payload))
        if path == "/api/probe":
            return self._send_json(http, 200, self._probe(payload))
        if path == "/api/check":
            return self._send_json(http, 200, self._check(payload))
        if path == "/api/browse":
            chosen = pick_folder(str(payload.get("initial") or ""))
            return self._send_json(http, 200, {"ok": True, "path": chosen})
        if path == "/api/open-folder":
            return self._send_json(http, 200, self._open_folder(payload))
        if path == "/api/studio/transcribe":
            job = self.studio.start_transcription(
                str(payload.get("id") or ""),
                diarize=bool(payload.get("diarize")),
                speakers=_int_or(payload.get("speakers"), -1),
            )
            return self._send_json(
                http, 200, {"ok": True, "job": self.studio.payload(job)}
            )
        if path == "/api/studio/cancel":
            cancelled = self.studio.cancel(str(payload.get("id") or ""))
            return self._send_json(http, 200, {"ok": True, "cancelled": cancelled})
        if path == "/api/studio/delete":
            deleted = self.studio.delete(str(payload.get("id") or ""))
            return self._send_json(http, 200, {"ok": True, "deleted": deleted})
        if path == "/api/studio/save":
            return self._send_json(http, 200, self._studio_save(payload))
        if path == "/api/translate/settings":
            return self._send_json(http, 200, self._translate_settings(payload))
        if path == "/api/translate/run":
            return self._send_json(http, 200, self._translate_run(payload))
        if path == "/api/translate/test":
            return self._send_json(http, 200, self._translate_test(payload))
        if path == "/api/translate/voices":
            return self._send_json(
                http,
                200,
                {
                    "ok": True,
                    "voices": list_voices(),
                    "engines": tts_engines.engine_status(),
                },
            )
        if path == "/api/translate/tts":
            return self._send_json(http, 200, self._translate_tts(payload))
        if path == "/api/translate/tts/install":
            return self._send_json(
                http, 200, self._translate_tts_install(payload)
            )
        if path == "/api/history/delete":
            deleted = delete_entry(str(payload.get("id") or ""))
            return self._send_json(http, 200, {"ok": True, "deleted": deleted})
        if path == "/api/history/clear":
            removed = clear_entries()
            return self._send_json(http, 200, {"ok": True, "removed": removed})
        if path == "/api/close":
            self.request_close(payload.get("page"))
            return self._send_json(http, 200, {"ok": True})
        if path == "/api/quit":
            self._send_json(http, 200, {"ok": True})
            threading.Thread(target=self.stop, name="typi3t-webui-stop", daemon=True).start()
            return
        return self._send_json(http, 404, {"ok": False, "error": "not found"})

    def _studio_save(self, payload: dict) -> dict:
        job = self.studio.get(str(payload.get("id") or ""))
        if job is None:
            raise StudioError("job not found")
        fmt = str(payload.get("format") or "txt").lower()
        if fmt not in ("txt", "srt", "json"):
            raise StudioError("unsupported export format: %s" % fmt)
        segments = self._clean_segments(payload.get("segments"))
        if not segments:
            raise StudioError("متنی برای ذخیره وجود ندارد.")
        default = Path(job.name).with_suffix("." + fmt).name
        filters = {
            "txt": [("متن ساده", "*.txt")],
            "srt": [("زیرنویس SubRip", "*.srt")],
            "json": [("JSON", "*.json")],
        }[fmt]
        target = save_file(default, filters)
        if not target:
            return {"ok": True, "cancelled": True}
        content = export_content(fmt, job.name, segments, job.duration)
        try:
            Path(target).write_text(content, encoding="utf-8")
        except OSError as exc:
            raise StudioError("ذخیره نشد: %s" % exc) from exc
        return {"ok": True, "path": target}

    @staticmethod
    def _clean_segments(raw) -> list[dict]:
        if not isinstance(raw, list):
            return []
        cleaned = []
        for entry in raw[:10000]:
            if not isinstance(entry, dict):
                continue
            text = str(entry.get("text") or "").strip()
            if not text:
                continue
            cleaned.append(
                {
                    "start": max(0.0, _float_or(entry.get("start"), 0.0)),
                    "end": max(0.0, _float_or(entry.get("end"), 0.0)),
                    "speaker": entry.get("speaker") or None,
                    "text": text,
                }
            )
        return cleaned

    # -- translation -----------------------------------------------------

    def _translate_settings(self, payload: dict) -> dict:
        # Validate the new endpoint/model first so a rejected form never
        # touches the stored key.
        settings = settings_from_payload(payload, self.translate.settings)
        if payload.get("clear_key"):
            self.translate.clear_key()
        key = str(payload.get("api_key") or "").strip()
        if key:
            if len(key) > 500:
                raise TranslateError("کلید API بیش از حد بلند است.")
            self.translate.write_key(key)
        self.translate.settings = settings
        self.translate.save()
        return {"ok": True, "settings": self.translate.payload()}

    def _translate_run(self, payload: dict) -> dict:
        text = str(payload.get("text") or "")
        current = self.translate.settings
        settings = settings_from_payload(
            {
                "provider": payload.get("provider", current.provider),
                "base_url": payload.get("base_url", current.base_url),
                "model": payload.get("model", current.model),
                "source": payload.get("source", current.source),
                "target": payload.get("target", current.target),
                "voice": current.voice,
                "timeout": payload.get("timeout", current.timeout),
            },
            current,
        )
        result = translate_text(text, settings, self.translate.read_key())
        # Remember the language pair; saving is cheap and keeps the page
        # consistent after a restart.
        if (
            settings.source != current.source
            or settings.target != current.target
        ):
            self.translate.settings.source = settings.source
            self.translate.settings.target = settings.target
            self.translate.save()
        return {"ok": True, **result}

    def _translate_test(self, payload: dict) -> dict:
        current = self.translate.settings
        settings = settings_from_payload(
            {
                "provider": payload.get("provider", current.provider),
                "base_url": payload.get("base_url", current.base_url),
                "model": payload.get("model", current.model),
                "source": current.source,
                "target": current.target,
                "voice": current.voice,
            },
            current,
        )
        # A key typed into the form but not saved yet should still be testable.
        key = str(payload.get("api_key") or "").strip() or self.translate.read_key()
        return {"ok": True, **probe_provider(settings, key)}

    def _translate_tts(self, payload: dict) -> dict:
        text = str(payload.get("text") or "").strip()
        if not text:
            raise TranslateError("متنی برای خواندن نیست.")
        current = self.translate.settings
        engine = str(payload.get("engine") or current.tts_engine or "sapi")
        default_voice = current.voice if engine == current.tts_engine else ""
        voice = str(payload.get("voice", default_voice) or "").strip()
        try:
            speed = float(
                payload.get("speed", current.tts_speed) or current.tts_speed
            )
        except (TypeError, ValueError) as exc:
            raise TranslateError("سرعت خواندن باید عدد باشد.") from exc
        self.tts_dir.mkdir(parents=True, exist_ok=True)
        identifier = secrets.token_hex(6)
        path = self.tts_dir / (identifier + ".wav")
        tts_engines.synthesize(
            text,
            path,
            engine=engine,
            voice=voice,
            speed=speed,
        )
        prune_tts(self.tts_dir)
        return {
            "ok": True,
            "id": identifier + ".wav",
            "duration": round(probe_duration(path), 2),
            "engine": engine,
            "voice": voice,
        }

    def _translate_tts_install(self, payload: dict) -> dict:
        engine = str(payload.get("engine") or "").strip()
        voice = str(payload.get("voice") or "").strip()
        result = tts_engines.install_engine(engine, voice)
        return {
            "ok": True,
            "engines": tts_engines.engine_status(),
            **result,
        }

    # -- payloads --------------------------------------------------------

    def _config(self) -> ClientConfig:
        return load_config(self.config_file)

    def _config_payload(self) -> dict:
        config = self._config()
        values = asdict(config)
        values.pop("token", None)  # never hand the core token to the browser
        shenava = guessed_model_dir(config)
        tinyasr = guessed_tinyasr_dir(config)
        meta = {
            "version": __version__,
            "config_path": str(self.config_file),
            "autostart": launcher.autostart_path().is_file(),
            "core_running": launcher.port_open(config.host, config.port),
            "shenava": _dir_info(
                Path(shenava) if shenava else None, launcher.valid_model_dir
            ),
            "tinyasr": _dir_info(
                Path(tinyasr) if tinyasr else None, launcher.valid_tinyasr_dir
            ),
        }
        return {"ok": True, "values": values, "meta": meta}

    def _devices_payload(self) -> dict:
        try:
            devices = list_input_devices()
        except CaptureError as exc:
            return {"ok": False, "error": str(exc), "devices": []}
        try:
            default = default_input_device()
            default_index = default.index if default is not None else None
        except CaptureError:
            default_index = None
        return {
            "ok": True,
            "default": default_index,
            "devices": [
                {
                    "index": device.index,
                    "name": device.name,
                    "host_api": device.host_api,
                    "key": device.key,
                }
                for device in devices
            ],
        }

    def _models_payload(self) -> dict:
        config = self._config()
        shenava = guessed_model_dir(config)
        tinyasr = guessed_tinyasr_dir(config)
        return {
            "ok": True,
            "shenava": _dir_info(
                Path(shenava) if shenava else None, launcher.valid_model_dir
            ),
            "tinyasr": _dir_info(
                Path(tinyasr) if tinyasr else None, launcher.valid_tinyasr_dir
            ),
            "diarization": _dir_info(diarization_dir(), _diarization_ok),
        }

    # -- actions ---------------------------------------------------------

    def _save(self, payload: dict) -> dict:
        base = self._config()
        config = config_from_form(base, form_from_payload(payload))
        save_config(config, self.config_file)

        warnings: list[str] = []
        if "autostart" in payload:
            try:
                if bool(payload["autostart"]):
                    launcher.enable_autostart()
                else:
                    launcher.disable_autostart()
            except OSError as exc:
                warnings.append("autostart: %s" % exc)

        result = self._config_payload()
        result["warnings"] = warnings
        result["message"] = "ذخیره شد؛ برای اعمال، typi3t را دوباره اجرا کن."
        return result

    def _probe(self, payload: dict) -> dict:
        source = str(payload.get("source") or "microphone")
        if source == "system":
            level = probe_loopback(seconds=1.0)
            return {
                "ok": True,
                "level": level,
                "good": level >= 0.05,
                "label": "صدای سیستم",
            }
        index = payload.get("device")
        if index in (None, ""):
            device = default_input_device()
            index = device.index if device is not None else None
        if index is None:
            raise CaptureError("no microphone found")
        level = probe_device(int(index), seconds=1.0)
        return {
            "ok": True,
            "level": level,
            "good": level >= 0.05,
            "label": "میکروفن",
        }

    def _check(self, payload: dict) -> dict:
        model = str(payload.get("model_dir") or "").strip()
        tiny = str(payload.get("tinyasr_dir") or "").strip()
        tinyasr_dir = Path(tiny) if tiny else None
        return {
            "ok": True,
            "shenava_ok": launcher.valid_model_dir(Path(model)) if model else False,
            "tinyasr_ok": launcher.valid_tinyasr_dir(tinyasr_dir),
        }

    def _open_folder(self, payload: dict) -> dict:
        config = self._config()
        key = str(payload.get("key") or "")
        paths = {
            "config": config_dir(),
            "shenava": Path(guessed_model_dir(config) or ""),
            "tinyasr": Path(guessed_tinyasr_dir(config) or ""),
            "diarization": diarization_dir(),
        }
        target = paths.get(key)
        if target is None or not target.is_dir():
            return {"ok": False, "error": "folder not found"}
        if os.name == "nt":
            os.startfile(str(target))  # noqa: S606 - Windows shell open
        else:
            webbrowser.open(target.as_uri())
        return {"ok": True, "path": str(target)}


def run_webui(
    config_file: str | Path | None = None,
    page: str = "home",
    *,
    open_window: bool = True,
) -> int:
    """Open the web shell and block until its window closes."""
    target = Path(config_file) if config_file is not None else config_path()
    try:
        load_config(target)
    except ConfigError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    chosen = page if page in PAGES else "home"
    shell = WebShell(target).start()
    try:
        print("[web] %s" % shell.url(chosen), flush=True)
        if open_window and not shell.open_window(shell.url(chosen)):
            raise WebUIUnavailable(
                "Edge/Chrome was not found and the default browser refused to open"
            )
        shell.wait()
    except KeyboardInterrupt:
        pass
    finally:
        shell.stop()
        shell.close_browser()
    return 0
