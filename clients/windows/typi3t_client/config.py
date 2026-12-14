"""Client configuration stored as JSON next to the OS config dir."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_DIR_NAME = "typi3t"
CONFIG_FILE_NAME = "client.json"


class ConfigError(ValueError):
    """Raised when the client config is invalid."""


@dataclass
class ClientConfig:
    """User-facing client settings."""

    host: str = "127.0.0.1"
    port: int = 8765
    token: str = ""
    hotkey: str = "ctrl+alt+space"
    hotkey_mode: str = "push-to-talk"
    cancel_on_escape: bool = True
    save_history: bool = True
    polish: bool = False
    polish_prompt: str = ""
    language: str = "fa"
    sample_rate: int = 16000
    device: int | None = None
    device_key: str | None = None
    prefer_wasapi: bool = True
    capture_source: str = "microphone"
    system_device: str | None = None
    profile: str = "normal"
    model_dir: str | None = None
    backend: str = "shenava"
    tinyasr_dir: str | None = None
    tinyasr_beam: int = 4
    tinyasr_langs: str = "fa"
    inject_method: str = "sendinput"
    overlay_style: str = "pill"
    replacements: dict[str, str] = field(default_factory=dict)
    max_seconds: float = 120.0
    show_partial: bool = False
    streaming: bool = True
    stream_threshold: float = 0.02
    stream_silence_seconds: float = 1.2
    stream_min_seconds: float = 1.5
    stream_max_seconds: float = 10.0
    preview: bool = True
    preview_interval_seconds: float = 1.5
    preview_window_seconds: float = 4.0

    def validate(self) -> None:
        if not self.host:
            raise ConfigError("host must not be empty")
        if not isinstance(self.port, int) or not 0 < self.port < 65536:
            raise ConfigError("port must be between 1 and 65535")
        if self.inject_method not in ("sendinput", "clipboard"):
            raise ConfigError("inject_method must be 'sendinput' or 'clipboard'")
        if self.overlay_style not in ("pill", "tk"):
            raise ConfigError("overlay_style must be 'pill' or 'tk'")
        if not isinstance(self.replacements, dict):
            raise ConfigError("replacements must be an object of phrase pairs")
        try:
            from .replacements import clean_replacements

            clean_replacements(self.replacements)
        except ValueError as exc:
            raise ConfigError(str(exc)) from exc
        if self.hotkey_mode not in ("push-to-talk", "toggle"):
            raise ConfigError("hotkey_mode must be 'push-to-talk' or 'toggle'")
        if not isinstance(self.sample_rate, int) or self.sample_rate < 8000:
            raise ConfigError("sample_rate must be >= 8000")
        if self.max_seconds <= 0:
            raise ConfigError("max_seconds must be positive")
        if self.device is not None and (not isinstance(self.device, int) or self.device < 0):
            raise ConfigError("device must be a non-negative index or null")
        if self.device_key is not None and not isinstance(self.device_key, str):
            raise ConfigError("device_key must be a string or null")
        if not isinstance(self.prefer_wasapi, bool):
            raise ConfigError("prefer_wasapi must be a boolean")
        if self.capture_source not in ("microphone", "system"):
            raise ConfigError("capture_source must be 'microphone' or 'system'")
        if self.system_device is not None and not isinstance(self.system_device, str):
            raise ConfigError("system_device must be a string or null")
        if self.profile not in ("normal", "classroom"):
            raise ConfigError("profile must be 'normal' or 'classroom'")
        if self.model_dir is not None and not isinstance(self.model_dir, str):
            raise ConfigError("model_dir must be a string or null")
        if self.backend not in ("shenava", "tinyasr", "fake"):
            raise ConfigError("backend must be 'shenava', 'tinyasr' or 'fake'")
        if self.tinyasr_dir is not None and not isinstance(self.tinyasr_dir, str):
            raise ConfigError("tinyasr_dir must be a string or null")
        if not isinstance(self.tinyasr_beam, int) or self.tinyasr_beam < 0:
            raise ConfigError("tinyasr_beam must be a non-negative integer")
        if not isinstance(self.tinyasr_langs, str):
            raise ConfigError("tinyasr_langs must be a string")
        if not self.hotkey:
            raise ConfigError("hotkey must not be empty")
        if not isinstance(self.cancel_on_escape, bool):
            raise ConfigError("cancel_on_escape must be a boolean")
        if not isinstance(self.save_history, bool):
            raise ConfigError("save_history must be a boolean")
        if not isinstance(self.polish, bool):
            raise ConfigError("polish must be a boolean")
        if not isinstance(self.polish_prompt, str):
            raise ConfigError("polish_prompt must be a string")
        if len(self.polish_prompt) > 2000:
            raise ConfigError("polish_prompt is too long")
        if not 0.0 <= self.stream_threshold <= 1.0:
            raise ConfigError("stream_threshold must be between 0 and 1")
        if self.stream_silence_seconds <= 0:
            raise ConfigError("stream_silence_seconds must be positive")
        if self.stream_min_seconds <= 0:
            raise ConfigError("stream_min_seconds must be positive")
        if self.stream_max_seconds < self.stream_min_seconds:
            raise ConfigError("stream_max_seconds must be >= stream_min_seconds")
        if self.preview_interval_seconds <= 0:
            raise ConfigError("preview_interval_seconds must be positive")
        if self.preview_window_seconds <= 0:
            raise ConfigError("preview_window_seconds must be positive")


def config_dir() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or str(Path.home())
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / APP_DIR_NAME


def config_path() -> Path:
    return config_dir() / CONFIG_FILE_NAME


def load_config(path: str | Path | None = None) -> ClientConfig:
    target = Path(path) if path is not None else config_path()
    if not target.is_file():
        config = ClientConfig()
        config.validate()
        return config

    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError("cannot read config %s: %s" % (target, exc)) from exc

    if not isinstance(data, dict):
        raise ConfigError("config must be a JSON object")

    allowed = {field.name for field in fields(ClientConfig)}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ConfigError("unknown config keys: %s" % ", ".join(unknown))

    config = ClientConfig(**data)
    config.validate()
    return config


def save_config(config: ClientConfig, path: str | Path | None = None) -> Path:
    config.validate()
    target = Path(path) if path is not None else config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(asdict(config), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target
