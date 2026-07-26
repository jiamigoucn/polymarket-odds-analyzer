"""Shared domain models for WCPE Core MVP v0.1.

This module defines types and invariants only. Reconstruction and game-model
algorithms live outside this PR.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Any

from .constants import MODEL_VERSION, NUMERIC_TOLERANCE


class ContractScope(str, Enum):
    """Permanent contract scope boundaries.

    These values must not be merged through title heuristics.
    """

    REGULATION_90M = "REGULATION_90M"
    ADVANCE = "ADVANCE"
    EXTRA_TIME = "EXTRA_TIME"
    PENALTIES = "PENALTIES"
    TOTALS_90M = "TOTALS_90M"
    TOTALS_INCL_ET = "TOTALS_INCL_ET"


class Severity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    BLOCKING = "BLOCKING"


class DecisionEligibility(str, Enum):
    ELIGIBLE = "ELIGIBLE"
    BLOCKED = "BLOCKED"


class ReasonCode(str, Enum):
    OK = "OK"
    MR_PRICE_INVALID = "MR_PRICE_INVALID"
    MR_SCOPE_INVALID = "MR_SCOPE_INVALID"
    MR_CONSISTENCY_BLOCK = "MR_CONSISTENCY_BLOCK"
    MR_MONOTONICITY_BLOCK = "MR_MONOTONICITY_BLOCK"
    GM_KNOCKOUT_RULE_MISSING = "GM_KNOCKOUT_RULE_MISSING"
    GM_MODIFIER_DUPLICATE = "GM_MODIFIER_DUPLICATE"
    GM_INPUT_MISSING = "GM_INPUT_MISSING"
    GM_ERROR_BAND_INVALID = "GM_ERROR_BAND_INVALID"


def validate_probability_price(value: float, field_name: str = "price") -> float:
    """Return a probability price when it is strictly inside (0, 1)."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a numeric probability price")

    parsed = float(value)
    if not math.isfinite(parsed) or parsed <= 0.0 or parsed >= 1.0:
        raise ValueError(f"{field_name} must satisfy 0 < p < 1")

    return parsed


def _validate_optional_probability(value: float | None, field_name: str) -> float | None:
    if value is None:
        return None
    return validate_probability_price(value, field_name)


def _validate_probability_output(value: float, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be numeric")
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0.0 or parsed > 1.0:
        raise ValueError(f"{field_name} must satisfy 0 <= p <= 1")
    return parsed


def _require_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _coerce_enum(enum_type: type[Enum], value: Any, field_name: str) -> Enum:
    if isinstance(value, enum_type):
        return value
    try:
        return enum_type(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid {enum_type.__name__}") from exc


def _require_type(value: Any, expected_type: type, field_name: str) -> None:
    if not isinstance(value, expected_type):
        raise ValueError(f"{field_name} must be {expected_type.__name__}")


def _as_tuple(value: tuple[Any, ...] | list[Any], field_name: str) -> tuple[Any, ...]:
    if isinstance(value, tuple):
        return value
    if isinstance(value, list):
        return tuple(value)
    raise ValueError(f"{field_name} must be a tuple or list")


def _validate_trace_fields(
    snapshot_id: str,
    model_version: str,
    prediction_id: str,
    trace_id: str,
) -> None:
    _require_text(snapshot_id, "snapshot_id")
    _require_text(model_version, "model_version")
    _require_text(prediction_id, "prediction_id")
    _require_text(trace_id, "trace_id")


def _optional_float(value: float | None, field_name: str) -> float | None:
    if value is None:
        return None
    return _required_float(value, field_name)


def _required_float(value: float, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be numeric")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"{field_name} must be finite")
    return parsed


def _optional_text(value: str | None, field_name: str) -> str | None:
    if value is None:
        return None
    return _require_text(value, field_name)


def _same_optional_float(left: float | None, right: float | None) -> bool:
    if left is None or right is None:
        return left is right
    return abs(left - right) <= NUMERIC_TOLERANCE


def _validate_matching_field(
    parent: Any,
    child: Any,
    parent_name: str,
    child_name: str,
    field_name: str,
) -> None:
    if getattr(parent, field_name) != getattr(child, field_name):
        raise ValueError(f"{child_name}.{field_name} must match {parent_name}.{field_name}")


def _validate_matching_value(
    parent_value: Any,
    child_value: Any,
    parent_field: str,
    child_field: str,
) -> None:
    if parent_value != child_value:
        raise ValueError(f"{child_field} must match {parent_field}")


def _validate_matching_fields(
    parent: Any,
    child: Any,
    parent_name: str,
    child_name: str,
    field_names: tuple[str, ...],
) -> None:
    for field_name in field_names:
        _validate_matching_field(parent, child, parent_name, child_name, field_name)


@dataclass(frozen=True)
class EventIdentity:
    event_id: str
    slug: str
    name: str

    def __post_init__(self) -> None:
        _require_text(self.event_id, "event_id")
        _require_text(self.slug, "slug")
        _require_text(self.name, "name")


@dataclass(frozen=True)
class MarketIdentity:
    event: EventIdentity
    market_id: str
    title: str
    contract_scope: ContractScope
    outcome_name: str
    clob_token_id: str | None = None
    line: float | None = None

    def __post_init__(self) -> None:
        _require_type(self.event, EventIdentity, "event")
        _require_text(self.market_id, "market_id")
        _require_text(self.title, "title")
        _require_text(self.outcome_name, "outcome_name")
        object.__setattr__(
            self,
            "contract_scope",
            _coerce_enum(ContractScope, self.contract_scope, "contract_scope"),
        )
        object.__setattr__(self, "clob_token_id", _optional_text(self.clob_token_id, "clob_token_id"))
        object.__setattr__(self, "line", _optional_float(self.line, "line"))


@dataclass(frozen=True)
class QuoteSnapshot:
    """CLOB quote snapshot with official executable semantics.

    CLOB BUY response is represented as best_bid. CLOB SELL response is
    represented as best_ask. Executable buy uses best_ask; executable sell uses
    best_bid.
    """

    snapshot_id: str
    model_version: str
    prediction_id: str
    trace_id: str
    market: MarketIdentity
    best_bid: float | None
    best_ask: float | None
    observed_at: str | None = None
    source: str = "polymarket_clob"

    @classmethod
    def from_clob_responses(
        cls,
        *,
        snapshot_id: str,
        prediction_id: str,
        trace_id: str,
        market: MarketIdentity,
        clob_buy_response: float | None,
        clob_sell_response: float | None,
        model_version: str = MODEL_VERSION,
        observed_at: str | None = None,
        source: str = "polymarket_clob",
    ) -> "QuoteSnapshot":
        return cls(
            snapshot_id=snapshot_id,
            model_version=model_version,
            prediction_id=prediction_id,
            trace_id=trace_id,
            market=market,
            best_bid=clob_buy_response,
            best_ask=clob_sell_response,
            observed_at=observed_at,
            source=source,
        )

    @property
    def executable_buy_price(self) -> float | None:
        return self.best_ask

    @property
    def executable_sell_price(self) -> float | None:
        return self.best_bid

    @property
    def spread(self) -> float | None:
        if self.best_bid is None or self.best_ask is None:
            return None
        return self.best_ask - self.best_bid

    def __post_init__(self) -> None:
        _validate_trace_fields(self.snapshot_id, self.model_version, self.prediction_id, self.trace_id)
        _require_type(self.market, MarketIdentity, "market")
        object.__setattr__(self, "best_bid", _validate_optional_probability(self.best_bid, "best_bid"))
        object.__setattr__(self, "best_ask", _validate_optional_probability(self.best_ask, "best_ask"))
        if self.best_bid is not None and self.best_ask is not None and self.best_bid > self.best_ask:
            raise ValueError("best_bid must not exceed best_ask")
        object.__setattr__(self, "observed_at", _optional_text(self.observed_at, "observed_at"))
        object.__setattr__(self, "source", _require_text(self.source, "source"))


@dataclass(frozen=True)
class OddsSnapshot:
    snapshot_id: str
    model_version: str
    prediction_id: str
    trace_id: str
    market: MarketIdentity
    quote: QuoteSnapshot
    executable_buy_price: float | None
    executable_sell_price: float | None
    spread: float | None

    @classmethod
    def from_quote(cls, quote: QuoteSnapshot) -> "OddsSnapshot":
        return cls(
            snapshot_id=quote.snapshot_id,
            model_version=quote.model_version,
            prediction_id=quote.prediction_id,
            trace_id=quote.trace_id,
            market=quote.market,
            quote=quote,
            executable_buy_price=quote.executable_buy_price,
            executable_sell_price=quote.executable_sell_price,
            spread=quote.spread,
        )

    def __post_init__(self) -> None:
        _validate_trace_fields(self.snapshot_id, self.model_version, self.prediction_id, self.trace_id)
        _require_type(self.market, MarketIdentity, "market")
        _require_type(self.quote, QuoteSnapshot, "quote")
        _validate_matching_fields(
            self,
            self.quote,
            "odds_snapshot",
            "quote",
            ("snapshot_id", "model_version", "prediction_id", "trace_id", "market"),
        )

        object.__setattr__(
            self,
            "executable_buy_price",
            _validate_optional_probability(self.executable_buy_price, "executable_buy_price"),
        )
        object.__setattr__(
            self,
            "executable_sell_price",
            _validate_optional_probability(self.executable_sell_price, "executable_sell_price"),
        )
        object.__setattr__(self, "spread", _optional_float(self.spread, "spread"))

        if not _same_optional_float(self.executable_buy_price, self.quote.best_ask):
            raise ValueError("executable_buy_price must equal best_ask")
        if not _same_optional_float(self.executable_sell_price, self.quote.best_bid):
            raise ValueError("executable_sell_price must equal best_bid")
        expected_spread = self.quote.spread
        if not _same_optional_float(self.spread, expected_spread):
            raise ValueError("spread must equal best_ask - best_bid")


@dataclass(frozen=True)
class ExecutableMarketState:
    snapshot_id: str
    model_version: str
    prediction_id: str
    trace_id: str
    market: MarketIdentity
    decision_eligibility: DecisionEligibility
    severity: Severity
    odds_snapshot: OddsSnapshot | None = None
    reason_codes: tuple[ReasonCode, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        _validate_trace_fields(self.snapshot_id, self.model_version, self.prediction_id, self.trace_id)
        _require_type(self.market, MarketIdentity, "market")
        object.__setattr__(
            self,
            "decision_eligibility",
            _coerce_enum(DecisionEligibility, self.decision_eligibility, "decision_eligibility"),
        )
        object.__setattr__(self, "severity", _coerce_enum(Severity, self.severity, "severity"))
        if self.odds_snapshot is not None:
            _require_type(self.odds_snapshot, OddsSnapshot, "odds_snapshot")
            _validate_matching_fields(
                self,
                self.odds_snapshot,
                "executable_market_state",
                "odds_snapshot",
                ("snapshot_id", "model_version", "prediction_id", "trace_id", "market"),
            )
        reason_codes = tuple(
            _coerce_enum(ReasonCode, code, "reason_codes")
            for code in _as_tuple(self.reason_codes, "reason_codes")
        )
        object.__setattr__(self, "reason_codes", reason_codes)
        _validate_blocking_state(self.severity, self.decision_eligibility)


@dataclass(frozen=True)
class Modifier:
    modifier_id: str
    feature_id: str
    target: str
    delta: float
    uncertainty: float
    source_id: str
    timestamp: str
    status: str
    deduplication_key: str

    def __post_init__(self) -> None:
        _require_text(self.modifier_id, "modifier_id")
        _require_text(self.feature_id, "feature_id")
        _require_text(self.target, "target")
        object.__setattr__(self, "delta", _required_float(self.delta, "delta"))
        uncertainty = _required_float(self.uncertainty, "uncertainty")
        if uncertainty < 0.0:
            raise ValueError("uncertainty must be a non-negative number")
        object.__setattr__(self, "uncertainty", uncertainty)
        _require_text(self.source_id, "source_id")
        _require_text(self.timestamp, "timestamp")
        _require_text(self.status, "status")
        _require_text(self.deduplication_key, "deduplication_key")


@dataclass(frozen=True)
class GameModelInput:
    snapshot_id: str
    model_version: str
    prediction_id: str
    trace_id: str
    event: EventIdentity
    market_states: tuple[ExecutableMarketState, ...] = field(default_factory=tuple)
    modifiers: tuple[Modifier, ...] = field(default_factory=tuple)
    assumptions: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        _validate_trace_fields(self.snapshot_id, self.model_version, self.prediction_id, self.trace_id)
        _require_type(self.event, EventIdentity, "event")
        market_states = _as_tuple(self.market_states, "market_states")
        modifiers = _as_tuple(self.modifiers, "modifiers")
        assumptions = _as_tuple(self.assumptions, "assumptions")
        for index, state in enumerate(market_states):
            _require_type(state, ExecutableMarketState, "market_states")
            state_name = f"market_states[{index}]"
            _validate_matching_fields(
                self,
                state,
                "game_model_input",
                state_name,
                ("snapshot_id", "model_version", "prediction_id", "trace_id"),
            )
            _validate_matching_value(
                self.event,
                state.market.event,
                "game_model_input.event",
                f"{state_name}.market.event",
            )
        for modifier in modifiers:
            _require_type(modifier, Modifier, "modifiers")
        for assumption in assumptions:
            _require_text(assumption, "assumptions")
        object.__setattr__(self, "market_states", market_states)
        object.__setattr__(self, "modifiers", modifiers)
        object.__setattr__(self, "assumptions", assumptions)


@dataclass(frozen=True)
class GameModelState:
    snapshot_id: str
    model_version: str
    prediction_id: str
    trace_id: str
    model_input: GameModelInput
    decision_eligibility: DecisionEligibility
    severity: Severity
    reason_codes: tuple[ReasonCode, ...] = field(default_factory=tuple)
    probabilities: dict[str, float] = field(default_factory=dict)
    error_band: tuple[float, float, float] | None = None
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    thesis_break_conditions: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        _validate_trace_fields(self.snapshot_id, self.model_version, self.prediction_id, self.trace_id)
        _require_type(self.model_input, GameModelInput, "model_input")
        _validate_matching_fields(
            self,
            self.model_input,
            "game_model_state",
            "model_input",
            ("snapshot_id", "model_version", "prediction_id", "trace_id"),
        )
        object.__setattr__(
            self,
            "decision_eligibility",
            _coerce_enum(DecisionEligibility, self.decision_eligibility, "decision_eligibility"),
        )
        object.__setattr__(self, "severity", _coerce_enum(Severity, self.severity, "severity"))
        reason_codes = tuple(
            _coerce_enum(ReasonCode, code, "reason_codes")
            for code in _as_tuple(self.reason_codes, "reason_codes")
        )
        object.__setattr__(self, "reason_codes", reason_codes)
        object.__setattr__(self, "probabilities", _validate_probabilities(self.probabilities))
        object.__setattr__(self, "error_band", _validate_error_band(self.error_band))
        object.__setattr__(self, "assumptions", _validate_text_tuple(self.assumptions, "assumptions"))
        object.__setattr__(
            self,
            "thesis_break_conditions",
            _validate_text_tuple(self.thesis_break_conditions, "thesis_break_conditions"),
        )
        _validate_blocking_state(self.severity, self.decision_eligibility)


def _validate_blocking_state(
    severity: Severity,
    decision_eligibility: DecisionEligibility,
) -> None:
    if severity == Severity.BLOCKING and decision_eligibility != DecisionEligibility.BLOCKED:
        raise ValueError("BLOCKING severity requires BLOCKED decision eligibility")


def _validate_probabilities(probabilities: dict[str, float]) -> dict[str, float]:
    if not isinstance(probabilities, dict):
        raise ValueError("probabilities must be a dict")
    validated: dict[str, float] = {}
    for key, value in probabilities.items():
        _require_text(key, "probability key")
        validated[key] = _validate_probability_output(value, f"probabilities[{key}]")
    return validated


def _validate_error_band(
    error_band: tuple[float, float, float] | list[float] | None,
) -> tuple[float, float, float] | None:
    if error_band is None:
        return None
    if not isinstance(error_band, (tuple, list)) or len(error_band) != 3:
        raise ValueError("error_band must contain low, mid, high")
    low, mid, high = (
        _validate_probability_output(error_band[0], "error_band.low"),
        _validate_probability_output(error_band[1], "error_band.mid"),
        _validate_probability_output(error_band[2], "error_band.high"),
    )
    if not low <= mid <= high:
        raise ValueError("error_band must satisfy low <= mid <= high")
    return (low, mid, high)


def _validate_text_tuple(value: tuple[str, ...] | list[str], field_name: str) -> tuple[str, ...]:
    items = _as_tuple(value, field_name)
    for item in items:
        _require_text(item, field_name)
    return tuple(items)
