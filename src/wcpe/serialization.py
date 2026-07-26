"""JSON-safe serialization helpers for WCPE dataclasses."""

from __future__ import annotations

from dataclasses import fields, is_dataclass
from enum import Enum
import json
import math
from typing import Any, Mapping


def to_json_safe(value: Any) -> Any:
    """Convert supported WCPE objects to JSON-safe Python values."""

    if is_dataclass(value) and not isinstance(value, type):
        return {
            item.name: to_json_safe(getattr(value, item.name))
            for item in fields(value)
        }

    if isinstance(value, Enum):
        return value.value

    if isinstance(value, tuple):
        return [to_json_safe(item) for item in value]

    if isinstance(value, list):
        return [to_json_safe(item) for item in value]

    if isinstance(value, Mapping):
        converted: dict[str, Any] = {}
        for key in sorted(value.keys(), key=lambda item: _json_key(item)):
            converted[_json_key(key)] = to_json_safe(value[key])
        return converted

    if value is None or isinstance(value, (str, bool, int)):
        return value

    if isinstance(value, float):
        if not math.isfinite(value):
            raise TypeError("non-finite floats are not JSON-safe")
        return value

    raise TypeError(f"{type(value).__name__} is not JSON-safe")


def to_stable_json(value: Any) -> str:
    """Serialize supported WCPE objects to stable JSON text."""

    return json.dumps(
        to_json_safe(value),
        ensure_ascii=True,
        separators=(",", ":"),
    )


def _json_key(value: Any) -> str:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, str):
        return value
    raise TypeError("JSON object keys must be strings or Enum values")
