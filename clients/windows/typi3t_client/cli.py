"""Command line entry point for the typi3t Windows client."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import __version__
from .app import DictationApp
from .capture import (
    CaptureError,
    MicRecorder,
    default_input_device,
    detect_best_device,
    find_device,
    list_input_devices,
    probe_device,
)
from .config import ClientConfig, ConfigError, config_path, load_config, save_config
from .controller import DictationController
from .history import append_entry as record_history
from .hotkey import HotkeyError, HotkeyListener, KeyboardHookListener
from .inject import InjectionError, inject_text
from .ipc import CoreError, VoiceClient
from .systemaudio import SystemAudioRecorder


def _enable_utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def _client(config: ClientConfig) -> VoiceClient:
    return VoiceClient(
        host=config.host,
        port=config.port,
        token=config.token,
        client_version=__version__,
    )


def settings_command(config: str | None) -> list[str]:
    """Command that opens the settings window as its own process."""
    path = str(config or config_path())
    if getattr(sys, "frozen", False):
        return [sys.executable, "--config", path, "settings"]
    return [sys.executable, "-m", "typi3t_client", "--config", path, "settings"]


def _cmd_config(args: argparse.Namespace) -> int:
    path = Path(args.config) if args.config else config_path()
    if args.init:
        config = ClientConfig()
        saved = save_config(config, path)
        print("config written to %s" % saved)
        return 0

    try:
        config = load_config(path)
    except ConfigError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    changed = False
    if args.backend is not None:
        config.backend = args.backend
        changed = True
    if args.tinyasr_dir is not None:
        config.tinyasr_dir = str(Path(args.tinyasr_dir))
        changed = True
    if changed:
        try:
            saved = save_config(config, path)
        except ConfigError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 2
        print("config written to %s" % saved)

    print("config: %s (%s)" % (path, "present" if path.is_file() else "defaults"))
    print("  host          = %s" % config.host)
    print("  port          = %s" % config.port)
    print("  token         = %s" % ("<set>" if config.token else "<empty>"))
    print("  hotkey        = %s" % config.hotkey)
    print("  hotkey_mode   = %s" % config.hotkey_mode)
    print("  language      = %s" % config.language)
    print("  sample_rate   = %s" % config.sample_rate)
    print("  device        = %s" % (config.device if config.device is not None else "<default>"))
    print("  device_key    = %s" % (config.device_key or "<none>"))
    source_detail = (
        (config.system_device or "default speaker")
        if config.capture_source == "system"
        else "microphone"
    )
    print("  source        = %s (%s)" % (config.capture_source, source_detail))
    print("  profile       = %s" % config.profile)
    print("  backend       = %s" % config.backend)
    print("  model_dir     = %s" % (config.model_dir or "<unset>"))
    print("  tinyasr_dir   = %s" % (config.tinyasr_dir or "<unset>"))
    print("  tinyasr_beam  = %s (langs %s)" % (config.tinyasr_beam, config.tinyasr_langs))
    print("  inject_method = %s" % config.inject_method)
    print("  overlay_style = %s" % config.overlay_style)
    print("  replacements  = %d rule(s)" % len(config.replacements))
    print("  max_seconds   = %s" % config.max_seconds)
    print("  streaming     = %s" % ("on" if config.streaming else "off"))
    print(
        "  preview       = %s (every %.1fs, last %.1fs)"
        % (
            "on" if config.preview else "off",
            config.preview_interval_seconds,
            config.preview_window_seconds,
        )
    )
    print(
        "  silence       = %ss (threshold %.3f)"
        % (config.stream_silence_seconds, config.stream_threshold)
    )
    return 0


def _cmd_devices(args: argparse.Namespace) -> int:
    _ = args
    try:
        devices = list_input_devices()
        default = default_input_device()
    except CaptureError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    if not devices:
        print("no input devices found")
        return 1

    default_index = default.index if default is not None else None
    for device in devices:
        marker = " (default)" if device.index == default_index else ""
        print(
            "[%d] %s%s  channels=%d  rate=%.0f  host=%s  key=%s"
            % (
                device.index,
                device.name,
                marker,
                device.channels,
                device.default_rate,
                device.host_api or "?",
                device.key,
            )
        )
    return 0


def _cmd_probe(args: argparse.Namespace) -> int:
    try:
        devices = list_input_devices()
    except CaptureError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    if not devices:
        print("no input devices found")
        return 1

    pinned = find_device(args.device, args.device_key, devices)
    candidates = [pinned] if pinned is not None else devices
    best = None
    best_level = -1.0
    for device in candidates:
        if device is None:
            continue
        try:
            level = probe_device(device.index, seconds=args.seconds)
        except CaptureError as exc:
            print("[%d] %s -> %s" % (device.index, device.name, exc))
            continue
        print("[%d] %s -> peak %.3f" % (device.index, device.name, level))
        if level > best_level:
            best = device
            best_level = level

    if best is None:
        print("no usable microphone")
        return 1

    print("best: [%d] %s (%s) peak %.3f" % (best.index, best.name, best.key, best_level))
    if args.save:
        try:
            config = load_config(args.config)
        except ConfigError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 2
        config.device = best.index
        config.device_key = best.key
        saved = save_config(config, Path(args.config) if args.config else None)
        print("config written to %s" % saved)
    return 0


def _cmd_inject(args: argparse.Namespace) -> int:
    try:
        count = inject_text(args.text, method=args.method)
    except InjectionError as exc:
        print("error: %s (%s)" % (exc, exc.code), file=sys.stderr)
        return 1

    print("injected %d characters" % count)
    return 0


def _cmd_once(args: argparse.Namespace) -> int:
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    seconds = max(0.5, float(args.seconds))
    if config.capture_source == "system":
        recorder = SystemAudioRecorder(
            sample_rate=config.sample_rate,
            device=config.system_device,
            max_seconds=max(seconds + 5.0, config.max_seconds),
        )
    else:
        recorder = MicRecorder(
            sample_rate=config.sample_rate,
            device=config.device if args.device is None else args.device,
            max_seconds=max(seconds + 5.0, config.max_seconds),
        )

    source = "the speakers" if config.capture_source == "system" else "the default microphone"
    print("recording %.1fs from %s..." % (seconds, source))
    try:
        recorder.start()
    except CaptureError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    try:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
    except KeyboardInterrupt:
        print("\nstopped early")
    finally:
        try:
            pcm = recorder.stop()
        except CaptureError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 2

    if not pcm:
        print("error: no audio was captured", file=sys.stderr)
        return 1

    client = _client(config)
    try:
        event = client.deliver_sync(
            pcm,
            sample_rate=config.sample_rate,
            language=config.language,
        )
    except CoreError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1

    text = str(event.get("text") or "").strip()
    print(text)

    if args.inject and text:
        try:
            count = inject_text(text, method=args.method or config.inject_method)
        except InjectionError as exc:
            print("error: %s (%s)" % (exc, exc.code), file=sys.stderr)
            return 1
        print("injected %d characters" % count)

    return 0


STATUS_STATES = {
    "done": "done",
    "recording": "recording",
    "capture_failed": "error",
    "core_failed": "error",
    "inject_failed": "error",
    "empty": "idle",
    "empty_transcript": "idle",
}

STATUS_MESSAGES = {
    "capture_failed": "میکروفن در دسترس نیست",
    "core_failed": "اتصال به هسته برقرار نشد",
    "inject_failed": "تزریق متن ممکن نشد",
    "empty": "صدایی ضبط نشد",
    "empty_transcript": "متنی تشخیص داده نشد",
}


def _cmd_testbox(args: argparse.Namespace) -> int:
    if os.name != "nt":
        print("error: the testbox command is only implemented on Windows", file=sys.stderr)
        return 2

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    if args.stream is not None:
        config.streaming = bool(args.stream)
    if args.device is not None:
        config.device = args.device
    if args.device_key is not None:
        config.device_key = args.device_key
    if getattr(args, "wasapi", None) is not None:
        config.prefer_wasapi = bool(args.wasapi)
    mode = args.mode or config.hotkey_mode

    from .testbox import run_testbox

    return run_testbox(config, mode)


def _cmd_settings(args: argparse.Namespace) -> int:
    if os.name != "nt":
        print("error: the settings window is only implemented on Windows", file=sys.stderr)
        return 2
    from .settings import run_settings

    if getattr(args, "tk", False):
        return run_settings(args.config)

    try:
        from .webui.server import WebUIUnavailable, run_webui

        return run_webui(args.config, page="settings")
    except WebUIUnavailable as exc:
        print("[ui] %s; using the Tk fallback" % exc, file=sys.stderr)
        return run_settings(args.config)
    except Exception as exc:  # noqa: BLE001 - the old window is the safety net
        print("[ui] web shell failed (%s); using the Tk fallback" % exc, file=sys.stderr)
        return run_settings(args.config)


def _cmd_ui(args: argparse.Namespace) -> int:
    if os.name != "nt":
        print("error: the web shell is only implemented on Windows", file=sys.stderr)
        return 2
    try:
        from .webui.server import run_webui

        return run_webui(args.config, page=getattr(args, "page", "home"))
    except Exception as exc:  # noqa: BLE001 - report, there is no Tk twin
        print("error: the web shell could not start: %s" % exc, file=sys.stderr)
        return 1


def _make_overlay(style: str, level_source):
    """Create the requested overlay, falling back to Tk when needed."""
    if style == "pill":
        try:
            from .pill import Pill

            return Pill(level_source=level_source), "pill"
        except Exception as exc:  # noqa: BLE001 - cosmetic, never fatal
            print("[ui] pill unavailable (%s); using the Tk overlay" % exc, file=sys.stderr)
    from .overlay import Overlay

    return Overlay(level_source=level_source), "overlay"


def _cmd_run(args: argparse.Namespace) -> int:
    if os.name != "nt":
        print("error: the run command is only implemented on Windows", file=sys.stderr)
        return 2

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2

    mode = args.mode or config.hotkey_mode
    if args.stream is not None:
        config.streaming = bool(args.stream)
    if args.preview is not None:
        config.preview = bool(args.preview)
    if args.device is not None:
        config.device = args.device
    if args.device_key is not None:
        config.device_key = args.device_key
    if getattr(args, "wasapi", None) is not None:
        config.prefer_wasapi = bool(args.wasapi)
    if config.capture_source == "system" and not config.streaming:
        print(
            "[source] system audio is typed while it plays; streaming enabled for this run",
            flush=True,
        )
        config.streaming = True
    if config.polish and config.streaming:
        print(
            "[polish] AI polish needs the whole transcript; streaming is off for this run",
            flush=True,
        )
        config.streaming = False

    client = _client(config)
    try:
        hello = client.handshake_sync()
    except CoreError as exc:
        print("error: cannot reach the core: %s" % exc, file=sys.stderr)
        print(
            "hint: start it with: python -m voicecore serve --port %d" % config.port,
            file=sys.stderr,
        )
        return 1

    capabilities = ", ".join((hello.get("server") or {}).get("capabilities", []))
    print(
        "core: %s (capabilities: %s)"
        % ((hello.get("server") or {}).get("version"), capabilities),
        flush=True,
    )

    stop_event = threading.Event()
    overlay = None
    tray = None
    ui_name = "console"
    escape_lock = threading.Lock()
    escape_listener = None
    polished_text = {"value": ""}

    def inject_processed(text: str, method: str = "sendinput") -> int:
        """Polish the transcript (opt-in) before typing it."""
        if config.polish and text.strip():
            try:
                from .webui.polish import polish_text

                polished = polish_text(
                    text, instruction=config.polish_prompt
                )
                if polished and polished != text:
                    print(
                        "[polish] %d -> %d chars"
                        % (len(text), len(polished)),
                        flush=True,
                    )
                    text = polished
                polished_text["value"] = text
            except Exception as exc:  # noqa: BLE001 - polish must not block dictation
                print("[polish] skipped: %s" % exc, file=sys.stderr)
        return inject_text(text, method=method)

    def set_escape_listener(active: bool) -> None:
        """Register Esc only while dictating so other apps keep their Esc."""
        nonlocal escape_listener
        if not config.cancel_on_escape:
            return
        with escape_lock:
            if active and escape_listener is None:
                tap = HotkeyListener(
                    "escape",
                    lambda: controller.request_cancel(),
                    hotkey_id=0x545A,
                    allow_bare=True,
                )
                try:
                    tap.start()
                except HotkeyError as exc:
                    print(
                        "[hotkey] Esc cancel disabled: %s" % exc,
                        file=sys.stderr,
                    )
                    return
                escape_listener = tap
            elif not active and escape_listener is not None:
                try:
                    escape_listener.stop()
                except Exception:  # noqa: BLE001 - teardown must not raise
                    pass
                escape_listener = None

    def ui_state(state: str) -> None:
        set_escape_listener(state == "recording")
        if overlay is not None:
            overlay.show(state)
        if tray is not None:
            tray.set_state(state)

    def ui_partial(text: str) -> None:
        if overlay is not None and text:
            overlay.show("recording", text)

    def open_settings() -> None:
        command = settings_command(args.config)
        try:
            subprocess.Popen(command)
        except OSError as exc:  # noqa: BLE001 - tray action must not crash
            print("[settings] %s" % exc, file=sys.stderr)

    app = DictationApp(
        config,
        client=client,
        injector=inject_processed,
        on_state=ui_state,
        on_partial=ui_partial,
        log=print,
    )

    def on_result(status: str, text: str) -> None:
        typed = polished_text["value"] or text
        polished_text["value"] = ""
        if status == "done" and config.save_history and typed.strip():
            record_history(typed)
        if overlay is None:
            return
        state = STATUS_STATES.get(status, "idle")
        detail = text if status == "done" else STATUS_MESSAGES.get(status, "")
        overlay.show(state, detail)

    controller = DictationController(app, on_result=on_result, log=print)

    if not args.no_overlay:
        style = args.overlay_style or config.overlay_style
        try:
            overlay, ui_name = _make_overlay(style, lambda: controller.level)
        except Exception as exc:  # noqa: BLE001 - overlay is optional
            ui_name = "console"
            print("[ui] overlay disabled: %s" % exc, file=sys.stderr)

    listener = HotkeyListener(config.hotkey, lambda: controller.request_toggle())
    if mode == "push-to-talk":
        listener = KeyboardHookListener(
            config.hotkey,
            on_press=lambda: controller.request_start(),
            on_release=lambda: controller.request_stop(),
        )

    quit_listener = None
    if not args.no_quit_hotkey:
        try:
            quit_listener = HotkeyListener(args.quit_hotkey, lambda: shutdown())
        except HotkeyError as exc:
            print("[hotkey] quit hotkey disabled: %s" % exc, file=sys.stderr)

    if not args.no_tray:
        try:
            from .tray import start_tray

            tray = start_tray(
                controller,
                lambda: shutdown(),
                log=print,
                on_settings=open_settings,
            )
        except Exception as exc:  # noqa: BLE001 - tray is optional
            print("[tray] %s" % exc, file=sys.stderr)

    def shutdown() -> None:
        if stop_event.is_set():
            return
        stop_event.set()
        set_escape_listener(False)
        for handle in (listener, quit_listener):
            if handle is not None:
                try:
                    handle.stop()
                except Exception:  # noqa: BLE001
                    pass
        controller.shutdown()
        if tray is not None:
            tray.stop()
        if overlay is not None:
            overlay.close()

    controller.start()
    try:
        listener.start()
    except HotkeyError as exc:
        print("error: %s" % exc, file=sys.stderr)
        shutdown()
        return 1

    if quit_listener is not None:
        try:
            quit_listener.start()
        except HotkeyError as exc:
            print("[hotkey] quit hotkey disabled: %s" % exc, file=sys.stderr)
            quit_listener = None

    ui_label = ui_name if overlay is not None else "console"
    print(
        "READY hotkey=%s mode=%s stream=%s preview=%s polish=%s core=%s:%d inject=%s ui=%s quit=%s"
        % (
            config.hotkey,
            mode,
            "on" if config.streaming else "off",
            "on" if config.preview else "off",
            "on" if config.polish else "off",
            config.host,
            config.port,
            config.inject_method,
            ui_label,
            args.quit_hotkey if quit_listener is not None else "off",
        ),
        flush=True,
    )
    if mode == "push-to-talk":
        if config.streaming:
            print(
                "hold the hotkey and speak; text is typed at short pauses, release to finish",
                flush=True,
            )
        else:
            print("hold the hotkey to dictate, release to transcribe", flush=True)
    else:
        print("press the hotkey to start/stop dictation", flush=True)

    try:
        if overlay is not None:
            try:
                overlay.run()
            except Exception as exc:  # noqa: BLE001 - the overlay is optional
                print("[ui] overlay stopped: %s" % exc, file=sys.stderr)
                ui_label = "console"
                while not stop_event.wait(0.5):
                    pass
        else:
            while not stop_event.wait(0.5):
                pass
    except KeyboardInterrupt:
        print("\nstopping")
    finally:
        shutdown()
    return 0


def _cmd_selftest(args: argparse.Namespace) -> int:
    failures = 0

    def report(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        print("%s %s%s" % ("PASS" if ok else "FAIL", name, (": " + detail) if detail else ""))
        if not ok:
            failures += 1

    report("windows", os.name == "nt", os.name)

    try:
        import sounddevice

        report("sounddevice", True, sounddevice.__version__)
    except ImportError:
        report("sounddevice", False, "not installed")

    try:
        devices = list_input_devices()
        report("microphones", bool(devices), "%d input device(s)" % len(devices))
    except CaptureError as exc:
        report("microphones", False, str(exc))

    if os.name == "nt":
        try:
            from .systemaudio import list_loopback_devices

            loopbacks = list_loopback_devices()
            report(
                "system audio",
                bool(loopbacks),
                "%d loopback output(s)" % len(loopbacks),
            )
        except CaptureError as exc:
            report("system audio", False, str(exc))

    if os.name == "nt":
        try:
            from . import inject as inject_module

            inject_module._libs()
            report("sendinput", True)
        except Exception as exc:  # noqa: BLE001 - diagnostics only
            report("sendinput", False, str(exc))
    else:
        report("sendinput", False, "Windows only")

    try:
        config = load_config(args.config)
        report("config", True, str(args.config or config_path()))
    except ConfigError as exc:
        report("config", False, str(exc))
        config = ClientConfig()

    try:
        recorder = MicRecorder(
            sample_rate=config.sample_rate,
            device=config.device,
            max_seconds=3.0,
            prefer_wasapi=config.prefer_wasapi,
        )
        recorder.start()
        channels = recorder.channels
        host = recorder.host_api
        recorder.cancel()
        report(
            "capture",
            channels >= 1,
            "%s, %d channel(s) (stereo keeps the sample rate correct)"
            % (host or "unknown host", channels),
        )
    except CaptureError as exc:
        report("capture", False, str(exc))

    try:
        hello = _client(config).handshake_sync()
        report("core", True, str((hello.get("server") or {}).get("version")))
    except CoreError as exc:
        report("core", False, "%s (start it with: python -m voicecore serve)" % exc)

    print("selftest: %s" % ("PASS" if failures == 0 else "%d failure(s)" % failures))
    return 0 if failures == 0 else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="typi3t-client", description="typi3t Windows client")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", default=None, help="path to client.json")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run = subparsers.add_parser("run", help="listen for the hotkey and dictate")
    run.add_argument("--no-overlay", action="store_true", help="do not open the status overlay")
    run.add_argument(
        "--overlay-style",
        choices=("pill", "tk"),
        default=None,
        help="pill = glass layered window; tk = simple bar (default: config)",
    )
    run.add_argument("--no-tray", action="store_true", help="do not add a tray icon")
    run.add_argument(
        "--mode",
        choices=("push-to-talk", "toggle"),
        default=None,
        help="override hotkey_mode from the config",
    )
    run.add_argument(
        "--stream",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="type speech segments while recording (default: config)",
    )
    run.add_argument(
        "--preview",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="show live text in the overlay while speaking (default: config)",
    )
    run.add_argument(
        "--device",
        type=int,
        default=None,
        help="override the microphone device index",
    )
    run.add_argument(
        "--device-key",
        default=None,
        help="override the stable microphone key (name + host API)",
    )
    run.add_argument(
        "--wasapi",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="prefer the WASAPI input path on Windows (default: config)",
    )
    run.add_argument(
        "--quit-hotkey",
        default="ctrl+alt+shift+q",
        help="global hotkey that quits the client (default: ctrl+alt+shift+q)",
    )
    run.add_argument("--no-quit-hotkey", action="store_true", help="disable the quit hotkey")
    run.set_defaults(func=_cmd_run)

    testbox = subparsers.add_parser(
        "testbox",
        help="open a dialog that shows the mic level, transcript and typing",
    )
    testbox.add_argument(
        "--mode",
        choices=("push-to-talk", "toggle"),
        default=None,
        help="override hotkey_mode from the config",
    )
    testbox.add_argument(
        "--stream",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="type speech segments while recording (default: config)",
    )
    testbox.add_argument("--device", type=int, default=None)
    testbox.add_argument("--device-key", default=None)
    testbox.add_argument(
        "--wasapi",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="prefer the WASAPI input path on Windows (default: config)",
    )
    testbox.set_defaults(func=_cmd_testbox)

    once = subparsers.add_parser("once", help="record N seconds, transcribe, optionally inject")
    once.add_argument("--seconds", type=float, default=3.0)
    once.add_argument("--device", type=int, default=None)
    once.add_argument("--inject", action="store_true", help="type the transcript into the focused field")
    once.add_argument("--method", choices=("sendinput", "clipboard"), default=None)
    once.set_defaults(func=_cmd_once)

    devices = subparsers.add_parser("devices", help="list microphones")
    devices.set_defaults(func=_cmd_devices)

    probe = subparsers.add_parser("probe", help="measure microphones and pick the strongest")
    probe.add_argument("--device", type=int, default=None)
    probe.add_argument("--device-key", default=None)
    probe.add_argument("--seconds", type=float, default=0.35)
    probe.add_argument("--save", action="store_true", help="pin the winner in the config")
    probe.set_defaults(func=_cmd_probe)

    inject = subparsers.add_parser("inject", help="type text into the focused field")
    inject.add_argument("text")
    inject.add_argument("--method", choices=("sendinput", "clipboard"), default="sendinput")
    inject.set_defaults(func=_cmd_inject)

    selftest = subparsers.add_parser("selftest", help="check the client environment")
    selftest.set_defaults(func=_cmd_selftest)

    settings = subparsers.add_parser("settings", help="open the settings window")
    settings.add_argument(
        "--tk",
        action="store_true",
        help="use the old Tk window instead of the web shell",
    )
    settings.set_defaults(func=_cmd_settings)

    ui = subparsers.add_parser("ui", help="open the typi3t web shell")
    ui.add_argument(
        "--page",
        choices=("home", "studio", "translate", "models", "settings"),
        default="home",
        help="page to open first (default: home)",
    )
    ui.set_defaults(func=_cmd_ui)

    config = subparsers.add_parser("config", help="show or create the client config")
    config.add_argument("--init", action="store_true", help="write a default config file")
    config.add_argument(
        "--backend",
        choices=("shenava", "tinyasr", "fake"),
        default=None,
        help="select the ASR backend and save it",
    )
    config.add_argument(
        "--tinyasr-dir",
        default=None,
        help="path to the tinyasr directory (saved when given)",
    )
    config.set_defaults(func=_cmd_config)

    return parser


def main(argv: list[str] | None = None) -> int:
    _enable_utf8_console()
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
