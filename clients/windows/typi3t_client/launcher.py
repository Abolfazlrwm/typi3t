"""Single entry point: start the local core, then the dictation client.

The packaged app ships three executables::

    typi3t.exe         this launcher
    typi3t-core.exe    voicecore serve
    typi3t-client.exe  typi3t_client run

The launcher reads ``client.json``, makes sure it has a token and a model
directory, starts the core, waits until the port accepts connections, and only
then starts the client. When the client exits, the core is stopped too.

Only the standard library is used here so the launcher executable stays tiny.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

APP_DIR_NAME = "typi3t"
CONFIG_FILE_NAME = "client.json"
START_TIMEOUT_SECONDS = 120.0
CREATE_NEW_PROCESS_GROUP = 0x00000200


def config_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home())
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_DIR_NAME


def config_path() -> Path:
    return config_dir() / CONFIG_FILE_NAME


def read_config(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit("cannot read config %s: %s" % (path, exc)) from exc
    if not isinstance(data, dict):
        raise SystemExit("config %s must be a JSON object" % path)
    return data


def write_config(data: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def ensure_token(data: dict, path: Path) -> str:
    token = str(data.get("token") or "")
    if token:
        return token
    token = secrets.token_urlsafe(24)
    data["token"] = token
    write_config(data, path)
    return token


def _candidate_model_dirs(exe_dir: Path) -> list[Path]:
    values = [
        os.environ.get("TYPI3T_MODEL_DIR"),
        str(exe_dir / "models" / "shenava"),
        str(Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_DIR_NAME / "models" / "shenava"),
    ]
    return [Path(value) for value in values if value]


def _candidate_tinyasr_dirs(exe_dir: Path) -> list[Path]:
    values = [
        os.environ.get("TYPI3T_TINYASR_DIR"),
        str(exe_dir / "models" / "tinyasr"),
        str(Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_DIR_NAME / "models" / "tinyasr"),
    ]
    return [Path(value) for value in values if value]


def resolve_model_dir(data: dict, explicit: str | None, exe_dir: Path) -> Path | None:
    if explicit:
        return Path(explicit)
    configured = data.get("model_dir")
    if configured:
        return Path(configured)
    for candidate in _candidate_model_dirs(exe_dir):
        if (candidate / "model.onnx").is_file():
            return candidate
    return None


def resolve_tinyasr_dir(data: dict, explicit: str | None, exe_dir: Path) -> Path | None:
    if explicit:
        return Path(explicit)
    configured = data.get("tinyasr_dir")
    if configured:
        return Path(configured)
    for candidate in _candidate_tinyasr_dirs(exe_dir):
        if valid_tinyasr_dir(candidate):
            return candidate
    return None


def valid_model_dir(path: Path | None) -> bool:
    return path is not None and (path / "model.onnx").is_file() and (
        path / "tokens.txt"
    ).is_file()


def valid_tinyasr_dir(path: Path | None) -> bool:
    if path is None:
        return False
    return all(
        (path / name).is_file()
        for name in ("tinyasr.dll", "en-fa.tzf", "silero_vad.onnx")
    )


def _exe_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def _core_base(core_exe: str | None) -> list[str]:
    if core_exe:
        return [core_exe]
    sibling = _exe_dir() / "typi3t-core.exe"
    if sibling.is_file():
        return [str(sibling)]
    return [sys.executable, "-m", "voicecore"]


def core_command(
    backend: str,
    host: str,
    port: int,
    token: str,
    model_dir: Path | None,
    core_exe: str | None,
    tinyasr_dir: Path | None = None,
    beam: int = 4,
    langs: str = "fa",
) -> list[str]:
    command = _core_base(core_exe) + [
        "serve",
        "--host",
        host,
        "--port",
        str(port),
        "--token",
        token,
        "--backend",
        backend,
    ]
    if backend == "shenava" and model_dir is not None:
        command.extend(["--model-dir", str(model_dir)])
    if backend == "tinyasr" and tinyasr_dir is not None:
        command.extend(
            [
                "--tinyasr-dir",
                str(tinyasr_dir),
                "--beam",
                str(beam),
                "--langs",
                langs,
            ]
        )
    return command


def core_subcommand(
    subcommand: str,
    extra: list[str],
    backend: str,
    model_dir: Path | None,
    core_exe: str | None,
    tinyasr_dir: Path | None = None,
    beam: int = 4,
    langs: str = "fa",
) -> list[str]:
    """Build a one-shot core command (transcribe, bench) with the model flags."""
    command = _core_base(core_exe) + [subcommand] + list(extra) + ["--backend", backend]
    if backend == "shenava" and model_dir is not None:
        command.extend(["--model-dir", str(model_dir)])
    if backend == "tinyasr" and tinyasr_dir is not None:
        command.extend(
            [
                "--tinyasr-dir",
                str(tinyasr_dir),
                "--beam",
                str(beam),
                "--langs",
                langs,
            ]
        )
    return command


# Every subcommand the client understands. Anything else after the launcher
# flags is treated as a `run` argument, so `typi3t --mode toggle` keeps working.
CLIENT_SUBCOMMANDS = (
    "run",
    "testbox",
    "once",
    "devices",
    "probe",
    "inject",
    "selftest",
    "settings",
    "ui",
    "config",
)

# These inspect or edit local state only: no core, no model, no single-instance
# guard (a dictation session may already be running). selftest is not here: it
# pings the core, so the launcher starts one for it like a normal run.
CLIENT_STANDALONE = ("settings", "ui", "config", "devices", "probe", "inject")


def client_command(
    config: Path,
    passthrough: list[str],
    client_exe: str | None,
) -> list[str]:
    if client_exe:
        base = [client_exe]
    else:
        sibling = _exe_dir() / "typi3t-client.exe"
        if sibling.is_file():
            base = [str(sibling)]
        else:
            base = [sys.executable, "-m", "typi3t_client"]
    rest = list(passthrough)
    subcommand = "run"
    if rest and rest[0] in CLIENT_SUBCOMMANDS:
        subcommand = rest.pop(0)
    return base + ["--config", str(config), subcommand] + rest


def port_open(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_for_port(host: str, port: int, process, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if port_open(host, port):
            return True
        if process is not None and process.poll() is not None:
            return False
        time.sleep(0.2)
    return False


def _spawn(command: list[str]) -> subprocess.Popen:
    flags = CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    return subprocess.Popen(command, creationflags=flags)


def _stop(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10.0)
    except subprocess.TimeoutExpired:
        process.kill()


def _enable_utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        except (AttributeError, OSError):
            pass


_INSTANCE_MUTEX = None


def acquire_single_instance(name: str = "Local\\typi3t-launcher"):
    """Return a mutex handle, or None when another launcher already runs.

    Windows only; on other platforms this always returns a truthy sentinel.
    The handle must stay alive for the process lifetime.
    """
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        handle = kernel32.CreateMutexW(None, False, name)
        if not handle:
            return True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return None
        return handle
    except Exception:  # noqa: BLE001 - never block startup for a guard
        return True


def _resolve_backend(args, data: dict) -> str:
    if args.backend:
        return args.backend
    configured = str(data.get("backend") or "").strip()
    if configured in ("shenava", "tinyasr", "fake"):
        return configured
    return "shenava"


def _launcher_invocation() -> tuple[Path | None, str]:
    """Working directory and command that start this launcher again."""
    if getattr(sys, "frozen", False):
        return None, '"%s"' % sys.executable
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.is_file() else python
    # -m needs the package on sys.path, so the entry point changes directory first.
    return Path(__file__).resolve().parents[1], '"%s" -m typi3t_client.launcher' % interpreter


def autostart_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return (
        Path(base)
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
        / "Startup"
        / "typi3t.cmd"
    )


def enable_autostart() -> Path:
    path = autostart_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    cwd, command = _launcher_invocation()
    lines = ["@echo off"]
    if cwd is not None:
        lines.append('cd /d "%s"' % cwd)
    lines.append('start "" %s' % command)
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return path


def disable_autostart() -> Path | None:
    path = autostart_path()
    if path.is_file():
        path.unlink()
        return path
    return None


def main(argv: list[str] | None = None) -> int:
    _enable_utf8_console()
    parser = argparse.ArgumentParser(
        prog="typi3t",
        description="start the typi3t core and dictation client together",
    )
    parser.add_argument("--config", default=None, help="path to client.json")
    parser.add_argument("--model-dir", default=None, help="Shenava model directory")
    parser.add_argument(
        "--tinyasr-dir",
        default=None,
        help="tinyasr directory (tinyasr.dll + en-fa.tzf + silero_vad.onnx)",
    )
    parser.add_argument(
        "--backend",
        choices=("shenava", "tinyasr", "fake"),
        default=None,
        help="ASR backend (default: client.json, then shenava)",
    )
    parser.add_argument(
        "--beam",
        type=int,
        default=None,
        help="tinyasr beam width (default: client.json or 4)",
    )
    parser.add_argument("--core-exe", default=None)
    parser.add_argument("--client-exe", default=None)
    parser.add_argument(
        "--allow-multiple",
        action="store_true",
        help="skip the single-instance check",
    )
    parser.add_argument(
        "--autostart",
        choices=("enable", "disable", "status"),
        default=None,
        help="start typi3t at Windows sign-in (written to the Startup folder)",
    )
    parser.add_argument(
        "client_args",
        nargs=argparse.REMAINDER,
        help="extra arguments passed to the client run command",
    )
    args = parser.parse_args(argv)

    if args.autostart is not None:
        if args.autostart == "enable":
            print("[typi3t] autostart enabled: %s" % enable_autostart())
        elif args.autostart == "disable":
            removed = disable_autostart()
            print("[typi3t] autostart disabled" if removed else "[typi3t] autostart was not set")
        else:
            path = autostart_path()
            print("[typi3t] autostart %s: %s" % ("on" if path.is_file() else "off", path))
        return 0

    if args.client_args and args.client_args[0] in CLIENT_STANDALONE:
        # Local-only client commands: no core, no model, no single-instance
        # guard (the settings window and diagnostics can run beside dictation).
        command = client_command(
            Path(args.config) if args.config else config_path(),
            args.client_args,
            args.client_exe,
        )
        print("[client] %s" % args.client_args[0], flush=True)
        try:
            client = _spawn(command)
        except OSError as exc:
            print("error: cannot start the client: %s" % exc, file=sys.stderr)
            return 1
        return client.wait()

    path = Path(args.config) if args.config else config_path()
    data = read_config(path)
    token = ensure_token(data, path)
    host = str(data.get("host") or "127.0.0.1")
    port = int(data.get("port") or 8765)
    backend = _resolve_backend(args, data)
    beam = args.beam if args.beam is not None else int(data.get("tinyasr_beam") or 4)
    langs = str(data.get("tinyasr_langs") or "fa")

    model_dir = None
    tinyasr_dir = None
    if backend == "shenava":
        model_dir = resolve_model_dir(data, args.model_dir, _exe_dir())
        if not valid_model_dir(model_dir):
            print(
                "error: Shenava model not found.\n"
                "Put model.onnx + tokens.txt in %s\n"
                "or run: typi3t config --init and set \"model_dir\",\n"
                "or pass --model-dir PATH, or use --backend fake."
                % (_exe_dir() / "models" / "shenava"),
                file=sys.stderr,
            )
            return 2
        if data.get("model_dir") != str(model_dir):
            data["model_dir"] = str(model_dir)
            write_config(data, path)
    elif backend == "tinyasr":
        tinyasr_dir = resolve_tinyasr_dir(data, args.tinyasr_dir, _exe_dir())
        if not valid_tinyasr_dir(tinyasr_dir):
            print(
                "error: tinyasr files not found (tinyasr.dll, en-fa.tzf, silero_vad.onnx).\n"
                "Run scripts/get-tinyasr.ps1, put them in %s\n"
                "or pass --tinyasr-dir PATH."
                % (_exe_dir() / "models" / "tinyasr"),
                file=sys.stderr,
            )
            return 2
        if data.get("tinyasr_dir") != str(tinyasr_dir):
            data["tinyasr_dir"] = str(tinyasr_dir)
            write_config(data, path)

    one_shot = args.client_args[0] if args.client_args else ""
    if one_shot in ("transcribe", "bench"):
        # A file-level job: run the core in the foreground, no server, no
        # single-instance guard (a dictation session may already be running).
        command = core_subcommand(
            one_shot,
            args.client_args[1:],
            backend,
            model_dir,
            args.core_exe,
            tinyasr_dir=tinyasr_dir,
            beam=beam,
            langs=langs,
        )
        print("[core] %s" % " ".join(command[:3]), flush=True)
        try:
            return subprocess.call(command)
        except OSError as exc:
            print("error: cannot start the core: %s" % exc, file=sys.stderr)
            return 1

    global _INSTANCE_MUTEX
    if not args.allow_multiple:
        _INSTANCE_MUTEX = acquire_single_instance()
        if _INSTANCE_MUTEX is None:
            print("[typi3t] already running", file=sys.stderr)
            return 3

    core = None
    if port_open(host, port):
        print("[core] already running on %s:%d" % (host, port), flush=True)
    else:
        command = core_command(
            backend,
            host,
            port,
            token,
            model_dir,
            args.core_exe,
            tinyasr_dir=tinyasr_dir,
            beam=beam,
            langs=langs,
        )
        print("[core] starting %s" % " ".join(command[:2]), flush=True)
        try:
            core = _spawn(command)
        except OSError as exc:
            print("error: cannot start the core: %s" % exc, file=sys.stderr)
            return 1

        print("[core] loading the model...", flush=True)
        if not wait_for_port(host, port, core, START_TIMEOUT_SECONDS):
            print("error: the core did not start in time", file=sys.stderr)
            _stop(core)
            return 1
        print("[core] ready on %s:%d" % (host, port), flush=True)

    client = None
    try:
        command = client_command(path, args.client_args, args.client_exe)
        print("[client] starting the dictation client", flush=True)
        client = _spawn(command)
        return client.wait()
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        print("error: cannot start the client: %s" % exc, file=sys.stderr)
        return 1
    finally:
        _stop(client)
        _stop(core)


if __name__ == "__main__":
    raise SystemExit(main())
