"""Deterministic WCPE identifier helpers."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .serialization import to_json_safe


_ID_RE = re.compile(r"^[a-z]+_[0-9a-f]{32}$")


def canonical_json(value: Any) -> str:
    """Return a deterministic compact JSON representation."""

    return json.dumps(
        to_json_safe(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )


def make_stable_id(prefix: str, canonical_input: Any) -> str:
    """Generate a stable ID from canonical input without time or randomness."""

    if not isinstance(prefix, str) or not prefix.isalpha() or not prefix.islower():
        raise ValueError("prefix must contain only lowercase letters")
    payload = f"{prefix}\0{canonical_json(canonical_input)}".encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()[:32]
    return f"{prefix}_{digest}"


def make_snapshot_id(canonical_input: Any) -> str:
    return make_stable_id("snapshot", canonical_input)


def make_prediction_id(canonical_input: Any) -> str:
    return make_stable_id("prediction", canonical_input)


def make_trace_id(canonical_input: Any) -> str:
    return make_stable_id("trace", canonical_input)


def validate_snapshot_id(value: str) -> str:
    return _validate_id(value, "snapshot")


def validate_prediction_id(value: str) -> str:
    return _validate_id(value, "prediction")


def validate_trace_id(value: str) -> str:
    return _validate_id(value, "trace")


def _validate_id(value: str, prefix: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise ValueError(f"{prefix}_id is not a valid WCPE ID")
    if not value.startswith(f"{prefix}_"):
        raise ValueError(f"{prefix}_id must start with {prefix}_")
    return value
