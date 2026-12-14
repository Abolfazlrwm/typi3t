"""Official JSON Schema validation for protocol v1."""

from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from .errors import ProtocolError

_SCHEMA_RELATIVE = Path("protocol") / "v1" / "control.schema.json"


def _schema_path() -> Path:
    """Prefer the installed contract, then check the checkout and frozen app."""
    source = Path(__file__).resolve()
    candidates = [
        source.parents[1] / _SCHEMA_RELATIVE,  # wheel: voicecore/protocol/v1/
        source.parents[3] / _SCHEMA_RELATIVE,  # checkout: protocol/v1/
        source.parents[2] / _SCHEMA_RELATIVE,
    ]
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidates.append(Path(bundle) / _SCHEMA_RELATIVE)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


SCHEMA_PATH = _schema_path()


@lru_cache(maxsize=1)
def _validator() -> Any:
    try:
        from jsonschema import Draft202012Validator
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise RuntimeError(
            "jsonschema is required for protocol validation; run: pip install -e ."
        ) from exc

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def preload_validator() -> None:
    """Build the schema validator ahead of the first request (avoids a first-call stall)."""
    _validator()


def validate_schema(message: Any) -> Any:
    """Validate a message against protocol/v1/control.schema.json."""
    errors = sorted(_validator().iter_errors(message), key=lambda item: str(item.path))
    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.path) or "<root>"
        raise ProtocolError(f"schema validation failed at {location}: {first.message}")
    return message
