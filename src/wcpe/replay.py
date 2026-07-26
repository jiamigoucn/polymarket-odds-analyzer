"""Deterministic fixture-only replay foundation for WCPE."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping

from .domain import (
    ContractScope,
    EventIdentity,
    MarketIdentity,
    Modifier,
    QuoteSnapshot,
    validate_probability_price,
)
from .ids import validate_prediction_id, validate_snapshot_id, validate_trace_id


SUPPORTED_FIXTURE_VERSION = "wcpe-replay-fixture-0.1"
UTC_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
UTC_TIMESTAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


class ReplayErrorCode(str, Enum):
    FIXTURE_SCHEMA_INVALID = "FIXTURE_SCHEMA_INVALID"
    TIME_BOUNDARY_VIOLATION = "TIME_BOUNDARY_VIOLATION"
    FIXTURE_VERSION_UNSUPPORTED = "FIXTURE_VERSION_UNSUPPORTED"
    REFERENCE_MISSING = "REFERENCE_MISSING"
    DUPLICATE_IDENTIFIER = "DUPLICATE_IDENTIFIER"


class ReplayFixtureError(ValueError):
    def __init__(
        self,
        code: ReplayErrorCode,
        field_path: str,
        message: str,
    ) -> None:
        self.code = code
        self.field_path = field_path
        self.message = message
        super().__init__(f"{code.value} at {field_path}: {message}")


@dataclass(frozen=True)
class ReplayEventRecord:
    event: EventIdentity
    observed_at: str


@dataclass(frozen=True)
class ReplayMarketRecord:
    market: MarketIdentity
    observed_at: str


@dataclass(frozen=True)
class ReplayModifierRecord:
    modifier: Modifier
    observed_at: str
    available_at: str


@dataclass(frozen=True)
class ReplaySourceMetadata:
    source_id: str
    created_by: str
    created_at: str
    notes: str | None = None


@dataclass(frozen=True)
class ReplayResult:
    fixture_version: str
    snapshot_id: str
    model_version: str
    prediction_id: str
    trace_id: str
    snapshot_at: str
    event: ReplayEventRecord
    markets: tuple[ReplayMarketRecord, ...]
    quote_snapshots: tuple[QuoteSnapshot, ...]
    modifiers: tuple[ReplayModifierRecord, ...]
    source_metadata: ReplaySourceMetadata


def load_fixture(path: str | Path) -> Mapping[str, object]:
    """Read a UTF-8 JSON fixture from disk."""

    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ReplayFixtureError(
            ReplayErrorCode.FIXTURE_SCHEMA_INVALID,
            "fixture",
            f"could not read fixture: {exc}",
        ) from exc
    except UnicodeError as exc:
        raise ReplayFixtureError(
            ReplayErrorCode.FIXTURE_SCHEMA_INVALID,
            "fixture",
            "fixture is not valid UTF-8",
        ) from exc

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ReplayFixtureError(
            ReplayErrorCode.FIXTURE_SCHEMA_INVALID,
            "fixture",
            f"invalid JSON: {exc.msg}",
        ) from exc

    if not isinstance(data, Mapping):
        raise ReplayFixtureError(
            ReplayErrorCode.FIXTURE_SCHEMA_INVALID,
            "fixture",
            "top-level fixture must be an object",
        )

    return data


def validate_fixture(data: Mapping[str, object]) -> None:
    """Validate a replay fixture without returning reconstructed records."""

    _build_replay_result(data)


def replay_fixture(
    data_or_path: Mapping[str, object] | str | Path,
) -> ReplayResult:
    """Validate a fixture and build immutable replay records."""

    if isinstance(data_or_path, (str, Path)):
        data = load_fixture(data_or_path)
    else:
        data = data_or_path
    return _build_replay_result(data)


def _build_replay_result(data: Mapping[str, object]) -> ReplayResult:
    if not isinstance(data, Mapping):
        _raise_schema("fixture", "top-level fixture must be an object")

    _validate_keys(
        data,
        "fixture",
        required={
            "fixture_version",
            "snapshot_id",
            "model_version",
            "prediction_id",
            "trace_id",
            "snapshot_at",
            "event",
            "markets",
            "quotes",
            "modifiers",
            "source_metadata",
        },
        optional=set(),
    )

    fixture_version = _require_text(data["fixture_version"], "fixture_version")
    if fixture_version != SUPPORTED_FIXTURE_VERSION:
        raise ReplayFixtureError(
            ReplayErrorCode.FIXTURE_VERSION_UNSUPPORTED,
            "fixture_version",
            f"unsupported fixture version: {fixture_version}",
        )

    snapshot_id = _validate_id(
        data["snapshot_id"],
        "snapshot_id",
        validate_snapshot_id,
    )
    model_version = _require_text(data["model_version"], "model_version")
    prediction_id = _validate_id(
        data["prediction_id"],
        "prediction_id",
        validate_prediction_id,
    )
    trace_id = _validate_id(data["trace_id"], "trace_id", validate_trace_id)

    snapshot_at_dt, snapshot_at = _parse_utc_timestamp(data["snapshot_at"], "snapshot_at")
    event = _build_event(data["event"], snapshot_at_dt)
    markets = _build_markets(data["markets"], event.event, snapshot_at_dt)
    quote_snapshots = _build_quote_snapshots(
        data["quotes"],
        markets,
        snapshot_id=snapshot_id,
        model_version=model_version,
        prediction_id=prediction_id,
        trace_id=trace_id,
        snapshot_at=snapshot_at_dt,
    )
    modifiers = _build_modifiers(data["modifiers"], snapshot_at_dt)
    source_metadata = _build_source_metadata(data["source_metadata"])

    return ReplayResult(
        fixture_version=fixture_version,
        snapshot_id=snapshot_id,
        model_version=model_version,
        prediction_id=prediction_id,
        trace_id=trace_id,
        snapshot_at=snapshot_at,
        event=event,
        markets=tuple(sorted(markets, key=lambda record: record.market.market_id)),
        quote_snapshots=tuple(sorted(quote_snapshots, key=lambda quote: quote.market.market_id)),
        modifiers=tuple(sorted(modifiers, key=lambda record: record.modifier.modifier_id)),
        source_metadata=source_metadata,
    )


def _build_event(value: object, snapshot_at: datetime) -> ReplayEventRecord:
    event = _require_mapping(value, "event")
    _validate_keys(
        event,
        "event",
        required={"event_id", "slug", "name", "observed_at"},
        optional=set(),
    )
    observed_at_dt, observed_at = _parse_utc_timestamp(event["observed_at"], "event.observed_at")
    _ensure_not_after_snapshot(observed_at_dt, snapshot_at, "event.observed_at")
    try:
        event_identity = EventIdentity(
            event_id=_require_text(event["event_id"], "event.event_id"),
            slug=_require_text(event["slug"], "event.slug"),
            name=_require_text(event["name"], "event.name"),
        )
    except ReplayFixtureError:
        raise
    except ValueError as exc:
        _raise_schema("event", str(exc))
    return ReplayEventRecord(event=event_identity, observed_at=observed_at)


def _build_markets(
    value: object,
    event: EventIdentity,
    snapshot_at: datetime,
) -> tuple[ReplayMarketRecord, ...]:
    market_items = _require_list(value, "markets")
    records: list[ReplayMarketRecord] = []
    seen_market_ids: set[str] = set()
    seen_token_ids: set[str] = set()

    for index, item in enumerate(market_items):
        path = f"markets[{index}]"
        market = _require_mapping(item, path)
        _validate_keys(
            market,
            path,
            required={"market_id", "title", "contract_scope", "outcome_name", "observed_at"},
            optional={"clob_token_id", "line"},
        )
        market_id = _require_text(market["market_id"], f"{path}.market_id")
        if market_id in seen_market_ids:
            _raise_duplicate(f"{path}.market_id", f"duplicate market_id: {market_id}")
        seen_market_ids.add(market_id)

        clob_token_id = _optional_text(market.get("clob_token_id"), f"{path}.clob_token_id")
        if clob_token_id is not None:
            if clob_token_id in seen_token_ids:
                _raise_duplicate(
                    f"{path}.clob_token_id",
                    f"duplicate clob_token_id: {clob_token_id}",
                )
            seen_token_ids.add(clob_token_id)

        observed_at_dt, observed_at = _parse_utc_timestamp(market["observed_at"], f"{path}.observed_at")
        _ensure_not_after_snapshot(observed_at_dt, snapshot_at, f"{path}.observed_at")
        contract_scope = _contract_scope(market["contract_scope"], f"{path}.contract_scope")
        line = _optional_finite_number(market.get("line"), f"{path}.line")

        try:
            identity = MarketIdentity(
                event=event,
                market_id=market_id,
                title=_require_text(market["title"], f"{path}.title"),
                contract_scope=contract_scope,
                outcome_name=_require_text(market["outcome_name"], f"{path}.outcome_name"),
                clob_token_id=clob_token_id,
                line=line,
            )
        except ReplayFixtureError:
            raise
        except ValueError as exc:
            _raise_schema(path, str(exc))
        records.append(ReplayMarketRecord(market=identity, observed_at=observed_at))

    return tuple(records)


def _build_quote_snapshots(
    value: object,
    markets: tuple[ReplayMarketRecord, ...],
    *,
    snapshot_id: str,
    model_version: str,
    prediction_id: str,
    trace_id: str,
    snapshot_at: datetime,
) -> tuple[QuoteSnapshot, ...]:
    quote_items = _require_list(value, "quotes")
    markets_by_id = {record.market.market_id: record.market for record in markets}
    seen_market_ids: set[str] = set()
    quote_snapshots: list[QuoteSnapshot] = []

    for index, item in enumerate(quote_items):
        path = f"quotes[{index}]"
        quote = _require_mapping(item, path)
        _validate_keys(
            quote,
            path,
            required={"market_id", "best_bid", "best_ask", "observed_at"},
            optional={"source"},
        )
        market_id = _require_text(quote["market_id"], f"{path}.market_id")
        if market_id in seen_market_ids:
            _raise_duplicate(f"{path}.market_id", f"duplicate quote market_id: {market_id}")
        seen_market_ids.add(market_id)
        if market_id not in markets_by_id:
            raise ReplayFixtureError(
                ReplayErrorCode.REFERENCE_MISSING,
                f"{path}.market_id",
                f"quote references missing market_id: {market_id}",
            )

        best_bid = _optional_probability_price(quote["best_bid"], f"{path}.best_bid")
        best_ask = _optional_probability_price(quote["best_ask"], f"{path}.best_ask")
        if best_bid is not None and best_ask is not None and best_bid > best_ask:
            _raise_schema(path, "best_bid must not exceed best_ask")
        observed_at_dt, observed_at = _parse_utc_timestamp(quote["observed_at"], f"{path}.observed_at")
        _ensure_not_after_snapshot(observed_at_dt, snapshot_at, f"{path}.observed_at")
        source = _require_text(quote.get("source", "fixture"), f"{path}.source")

        try:
            quote_snapshots.append(
                QuoteSnapshot(
                    snapshot_id=snapshot_id,
                    model_version=model_version,
                    prediction_id=prediction_id,
                    trace_id=trace_id,
                    market=markets_by_id[market_id],
                    best_bid=best_bid,
                    best_ask=best_ask,
                    observed_at=observed_at,
                    source=source,
                )
            )
        except ReplayFixtureError:
            raise
        except ValueError as exc:
            _raise_schema(path, str(exc))

    missing_market_ids = set(markets_by_id) - seen_market_ids
    if missing_market_ids:
        market_id = sorted(missing_market_ids)[0]
        raise ReplayFixtureError(
            ReplayErrorCode.REFERENCE_MISSING,
            f"quotes[{market_id}]",
            f"market has no quote: {market_id}",
        )

    return tuple(quote_snapshots)


def _build_modifiers(
    value: object,
    snapshot_at: datetime,
) -> tuple[ReplayModifierRecord, ...]:
    modifier_items = _require_list(value, "modifiers")
    records: list[ReplayModifierRecord] = []
    seen_modifier_ids: set[str] = set()

    for index, item in enumerate(modifier_items):
        path = f"modifiers[{index}]"
        modifier = _require_mapping(item, path)
        _validate_keys(
            modifier,
            path,
            required={
                "modifier_id",
                "feature_id",
                "target",
                "delta",
                "uncertainty",
                "source_id",
                "timestamp",
                "observed_at",
                "available_at",
                "status",
                "deduplication_key",
            },
            optional=set(),
        )
        modifier_id = _require_text(modifier["modifier_id"], f"{path}.modifier_id")
        if modifier_id in seen_modifier_ids:
            _raise_duplicate(f"{path}.modifier_id", f"duplicate modifier_id: {modifier_id}")
        seen_modifier_ids.add(modifier_id)

        timestamp_dt, timestamp = _parse_utc_timestamp(modifier["timestamp"], f"{path}.timestamp")
        observed_at_dt, observed_at = _parse_utc_timestamp(modifier["observed_at"], f"{path}.observed_at")
        available_at_dt, available_at = _parse_utc_timestamp(
            modifier["available_at"],
            f"{path}.available_at",
        )
        if timestamp_dt > observed_at_dt:
            _raise_time_boundary(
                f"{path}.observed_at",
                "modifier observed_at must be on or after timestamp",
            )
        if observed_at_dt > available_at_dt:
            _raise_time_boundary(
                f"{path}.available_at",
                "modifier available_at must be on or after observed_at",
            )
        _ensure_not_after_snapshot(available_at_dt, snapshot_at, f"{path}.available_at")

        try:
            domain_modifier = Modifier(
                modifier_id=modifier_id,
                feature_id=_require_text(modifier["feature_id"], f"{path}.feature_id"),
                target=_require_text(modifier["target"], f"{path}.target"),
                delta=_required_finite_number(modifier["delta"], f"{path}.delta"),
                uncertainty=_required_non_negative_finite_number(
                    modifier["uncertainty"],
                    f"{path}.uncertainty",
                ),
                source_id=_require_text(modifier["source_id"], f"{path}.source_id"),
                timestamp=timestamp,
                status=_require_text(modifier["status"], f"{path}.status"),
                deduplication_key=_require_text(
                    modifier["deduplication_key"],
                    f"{path}.deduplication_key",
                ),
            )
        except ReplayFixtureError:
            raise
        except ValueError as exc:
            _raise_schema(path, str(exc))
        records.append(
            ReplayModifierRecord(
                modifier=domain_modifier,
                observed_at=observed_at,
                available_at=available_at,
            )
        )

    return tuple(records)


def _build_source_metadata(value: object) -> ReplaySourceMetadata:
    metadata = _require_mapping(value, "source_metadata")
    _validate_keys(
        metadata,
        "source_metadata",
        required={"source_id", "created_by", "created_at"},
        optional={"notes"},
    )
    _, created_at = _parse_utc_timestamp(metadata["created_at"], "source_metadata.created_at")
    notes = _optional_text(metadata.get("notes"), "source_metadata.notes")
    return ReplaySourceMetadata(
        source_id=_require_text(metadata["source_id"], "source_metadata.source_id"),
        created_by=_require_text(metadata["created_by"], "source_metadata.created_by"),
        created_at=created_at,
        notes=notes,
    )


def _validate_keys(
    data: Mapping[str, object],
    path: str,
    *,
    required: set[str],
    optional: set[str],
) -> None:
    actual = set(data.keys())
    missing = required - actual
    if missing:
        field = sorted(missing)[0]
        _raise_schema(f"{path}.{field}", "missing required field")
    unknown = actual - required - optional
    if unknown:
        field = sorted(unknown)[0]
        _raise_schema(f"{path}.{field}", "unknown field")


def _require_mapping(value: object, field_path: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        _raise_schema(field_path, "must be an object")
    return value


def _require_list(value: object, field_path: str) -> list[object]:
    if not isinstance(value, list):
        _raise_schema(field_path, "must be an array")
    return value


def _require_text(value: object, field_path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        _raise_schema(field_path, "must be a non-empty string")
    return value


def _optional_text(value: object, field_path: str) -> str | None:
    if value is None:
        return None
    return _require_text(value, field_path)


def _validate_id(value: object, field_path: str, validator: Any) -> str:
    text = _require_text(value, field_path)
    try:
        return validator(text)
    except ValueError as exc:
        _raise_schema(field_path, str(exc))


def _contract_scope(value: object, field_path: str) -> ContractScope:
    text = _require_text(value, field_path)
    try:
        return ContractScope(text)
    except ValueError:
        _raise_schema(field_path, "must be a valid ContractScope")


def _optional_probability_price(value: object, field_path: str) -> float | None:
    if value is None:
        return None
    try:
        return validate_probability_price(value, field_path)
    except ValueError as exc:
        _raise_schema(field_path, str(exc))


def _required_finite_number(value: object, field_path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _raise_schema(field_path, "must be a finite number")
    parsed = float(value)
    if not math.isfinite(parsed):
        _raise_schema(field_path, "must be a finite number")
    return parsed


def _required_non_negative_finite_number(value: object, field_path: str) -> float:
    parsed = _required_finite_number(value, field_path)
    if parsed < 0.0:
        _raise_schema(field_path, "uncertainty must be non-negative")
    return parsed


def _optional_finite_number(value: object, field_path: str) -> float | None:
    if value is None:
        return None
    return _required_finite_number(value, field_path)


def _parse_utc_timestamp(value: object, field_path: str) -> tuple[datetime, str]:
    text = _require_text(value, field_path)
    if UTC_TIMESTAMP_RE.fullmatch(text) is None:
        _raise_schema(field_path, "must use YYYY-MM-DDTHH:MM:SSZ UTC format")
    try:
        parsed = datetime.strptime(text, UTC_TIMESTAMP_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError as exc:
        _raise_schema(field_path, f"invalid UTC timestamp: {exc}")
    return parsed, parsed.strftime(UTC_TIMESTAMP_FORMAT)


def _ensure_not_after_snapshot(value: datetime, snapshot_at: datetime, field_path: str) -> None:
    if value > snapshot_at:
        _raise_time_boundary(field_path, "timestamp must be on or before snapshot_at")


def _raise_schema(field_path: str, message: str) -> None:
    raise ReplayFixtureError(ReplayErrorCode.FIXTURE_SCHEMA_INVALID, field_path, message)


def _raise_time_boundary(field_path: str, message: str) -> None:
    raise ReplayFixtureError(ReplayErrorCode.TIME_BOUNDARY_VIOLATION, field_path, message)


def _raise_duplicate(field_path: str, message: str) -> None:
    raise ReplayFixtureError(ReplayErrorCode.DUPLICATE_IDENTIFIER, field_path, message)
